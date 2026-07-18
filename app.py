import os
import logging
import threading
import openpyxl
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory, render_template

app = Flask(__name__, static_folder="static", template_folder="templates")

# In-memory bot execution state
bot_state = {
    "running": False,
    "logs": [],
    "last_run_timestamp": None
}

# Excel Database file name
EXCEL_FILE = "job_applications_log.xlsx"

# Custom Logging Handler to capture log records for live-streaming to the dashboard
class MemoryLogHandler(logging.Handler):
    def emit(self, record):
        try:
            log_entry = self.format(record)
            bot_state["logs"].append(log_entry)
        except Exception:
            pass

# Add memory logger handler to capture root logger outputs
memory_handler = MemoryLogHandler()
memory_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
memory_handler.setLevel(logging.INFO)
logging.getLogger().addHandler(memory_handler)

def read_excel_applications():
    """Reads the applications log Excel file and returns list of dictionaries."""
    if not os.path.exists(EXCEL_FILE):
        return []
    
    try:
        wb = openpyxl.load_workbook(EXCEL_FILE, data_only=True)
        ws = wb.active
        
        # Read all rows
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) <= 1:
            wb.close()
            return []
            
        headers = [h for h in rows[0]]
        applications = []
        
        # Parse records in reverse chronological order
        for row in reversed(rows[1:]):
            if not row or not any(row):
                continue
            record = {}
            for idx, key in enumerate(headers):
                val = row[idx] if idx < len(row) else ""
                
                # Format timestamps cleanly
                if isinstance(val, datetime):
                    val = val.strftime("%Y-%m-%d %H:%M:%S")
                elif val is None:
                    val = ""
                record[key] = val
            applications.append(record)
            
        wb.close()
        return applications
    except Exception as e:
        print(f"Error reading Excel file: {e}")
        return []

def run_bot_worker(greenhouse_list, lever_list, score_threshold, dry_run, headless, location):
    """Worker function executed inside a daemon thread."""
    global bot_state
    bot_state["running"] = True
    bot_state["last_run_timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    logging.info("Starting background job application run...")
    logging.info(f"Configuration - Dry Run: {dry_run}, Headless: {headless}, Location Filter: '{location}'")
    logging.info(f"Targets - Greenhouse: {greenhouse_list}, Lever: {lever_list}")
    
    try:
        from main import orchestrate_pipeline
        orchestrate_pipeline(
            lever_companies=lever_list,
            greenhouse_companies=greenhouse_list,
            score_threshold=score_threshold,
            dry_run=dry_run,
            headless=headless,
            location_filter=location
        )
        logging.info("Background job application run completed successfully!")
    except Exception as e:
        logging.error(f"Execution failed with exception: {e}")
    finally:
        bot_state["running"] = False

# API Routes
@app.route("/")
def index():
    """Serves the main aesthetic dashboard webpage."""
    return render_template("index.html")

@app.route("/api/applications", methods=["GET"])
def get_applications():
    """Returns parsed job application logs from the Excel sheet."""
    apps = read_excel_applications()
    return jsonify(apps)

@app.route("/api/status", methods=["GET"])
def get_status():
    """Returns the current bot execution state, active logs, and run status."""
    return jsonify({
        "running": bot_state["running"],
        "logs_count": len(bot_state["logs"]),
        "logs": bot_state["logs"],
        "last_run": bot_state["last_run_timestamp"]
    })

@app.route("/api/run", methods=["POST"])
def run_bot():
    """Triggers the background thread to run the bot pipeline."""
    global bot_state
    if bot_state["running"]:
        return jsonify({"success": False, "message": "Bot is already running."}), 400
        
    data = request.json or {}
    
    # Extract configs or fall back to sensible defaults
    greenhouse_raw = data.get("greenhouse", "phonepe, inmobi")
    lever_raw = data.get("lever", "")
    location = data.get("location", "Bangalore")
    dry_run = data.get("dry_run", True)
    headless = data.get("headless", True)
    threshold = int(data.get("threshold", 7))
    
    # Parse lists
    greenhouse_list = [c.strip().lower() for c in greenhouse_raw.split(",") if c.strip()]
    lever_list = [c.strip().lower() for c in lever_raw.split(",") if c.strip()]
    
    # Clear previous run logs
    bot_state["logs"] = []
    
    # Spawn background daemon thread
    thread = threading.Thread(
        target=run_bot_worker,
        args=(greenhouse_list, lever_list, threshold, dry_run, headless, location),
        daemon=True
    )
    thread.start()
    
    return jsonify({"success": True, "message": "Bot launched in background."})

# Static screenshots serving route
@app.route("/screenshots/<path:filename>")
def serve_screenshot(filename):
    """Serves captured screenshots of form completions from the project root."""
    return send_from_directory(os.getcwd(), filename)

if __name__ == "__main__":
    # Ensure Excel workbook exists initially via JobLogger
    from job_logger import JobLogger
    JobLogger()
    
    # Launch local server
    app.run(host="127.0.0.1", port=5000, debug=True)
