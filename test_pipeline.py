import os
import time
import socket
import http.server
import socketserver
import threading
from unittest.mock import patch
import config

# Import modules from our project
from scraper import JobScraper
from agent_brain import AgentBrain, JobScore, FormMapping, FormFieldMap
from applier import JobApplier
from captcha_solver import CaptchaSolver
from main import orchestrate_pipeline

PORT = 8080
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

class SafeHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIRECTORY, **kwargs)

def start_local_server():
    """Starts a local HTTP server in a separate background thread."""
    handler = SafeHTTPRequestHandler
    # Allow address reuse to prevent Port Blocked errors on rapid restarts
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("", PORT), handler)
    
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()
    print(f"Local server started on http://localhost:{PORT} serving files from {DIRECTORY}")
    return httpd

def run_test_pipeline():
    # Load candidate data from source of truth
    import json
    with open(os.path.join(DIRECTORY, "source_of_truth.json"), "r", encoding="utf-8") as f:
        candidate_data = json.load(f)
    
    first_name = candidate_data["personal_info"]["first_name"]
    last_name = candidate_data["personal_info"]["last_name"]
    email = candidate_data["personal_info"]["email"]

    # Start the local server
    server = start_local_server()
    time.sleep(1) # Let the server bind and start

    # Prepare mocked responses
    mock_score = JobScore(
        score=9,
        reasoning="Matches candidate's Python, FastAPI, and Docker experience perfectly.",
        matching_skills=["Python", "FastAPI", "Docker"],
        missing_skills=[]
    )

    mock_mappings = FormMapping(
        mappings=[
            FormFieldMap(selector="#first_name", value=first_name, field_type="text"),
            FormFieldMap(selector="#last_name", value=last_name, field_type="text"),
            FormFieldMap(selector="#email", value=email, field_type="text"),
            FormFieldMap(selector="#resume", value="RESUME_FILE_PATH", field_type="file"),
            FormFieldMap(selector="#sponsorship", value="no", field_type="select"),
            FormFieldMap(selector="#gender_female", value="True", field_type="radio")
        ]
    )

    # Patch the AI/API elements in AgentBrain and CaptchaSolver
    with patch.object(AgentBrain, '_load_candidate_data', return_value=candidate_data), \
         patch.object(AgentBrain, 'score_job', return_value=mock_score), \
         patch.object(AgentBrain, 'map_form_fields', return_value=mock_mappings), \
         patch.object(CaptchaSolver, 'solve_captcha', return_value="mocked-captcha-token-12345"):
        
        # Patch the JobScraper to yield our local mock URL
        with patch.object(JobScraper, 'scrape_lever', return_value=[{
            "title": "Software Engineer II",
            "url": f"http://localhost:{PORT}/mock_form.html",
            "company": "MockCompany",
            "categories": "Engineering",
            "source": "lever"
        }]):
            
            print("\n--- RUNNING PIPELINE TEST IN MOCK ENVIRONMENT ---")
            # Run orchestrator with dry_run=False to test actual form submission
            orchestrate_pipeline(
                lever_companies=["mock"],
                greenhouse_companies=[],
                score_threshold=7,
                dry_run=False,
                headless=True
            )
            print("--- PIPELINE TEST RUN COMPLETED ---")
            
    # Verify success by checking if submission screenshots were generated
    files = os.listdir(DIRECTORY)
    submit_screenshots = [f for f in files if f.startswith("submit_result_") and f.endswith(".png")]
    form_screenshots = [f for f in files if f.startswith("screenshot_") and f.endswith(".png")]
    
    print("\n--- TEST VALIDATION RESULTS ---")
    if form_screenshots:
        print(f"[OK] Form filled successfully! Screenshot saved as: {form_screenshots[0]}")
    else:
        print("[FAIL] Error: Form filled screenshot was not created.")
        
    if submit_screenshots:
        print(f"[OK] Form submitted successfully! Result screenshot saved as: {submit_screenshots[0]}")
    else:
        print("[FAIL] Error: Form submission screenshot was not created.")

    # Cleanup server
    server.shutdown()
    server.server_close()
    print("Local server stopped.")

if __name__ == "__main__":
    # Ensure OPENAI_API_KEY is dummy-populated for config verification
    if not os.environ.get("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = "mock-openai-key-value"
        config.OPENAI_API_KEY = "mock-openai-key-value"
    
    # Ensure CAPTCHA key is dummy-populated so solver is triggered in tests
    config.CAPTCHA_SOLVER_API_KEY = "mock-2captcha-key"
        
    run_test_pipeline()
