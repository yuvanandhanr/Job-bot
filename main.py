import os
import logging
import time
import argparse
from typing import List
import config
from scraper import JobScraper
from agent_brain import AgentBrain
from applier import JobApplier
from job_logger import JobLogger

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
)
logger = logging.getLogger(__name__)

def setup_dummy_files():
    """Creates fallback dummy files for resume uploads if they do not exist."""
    resume_path = "resume.pdf"
    cover_letter_path = "cover_letter.pdf"

    if not os.path.exists(resume_path):
        logger.info(f"Creating dummy resume: {resume_path}")
        with open(resume_path, "wb") as f:
            f.write(b"%PDF-1.4\n%mock resume file content for Jane Doe\n")

    if not os.path.exists(cover_letter_path):
        logger.info(f"Creating dummy cover letter: {cover_letter_path}")
        with open(cover_letter_path, "wb") as f:
            f.write(b"%PDF-1.4\n%mock cover letter file content for Jane Doe\n")

    return os.path.abspath(resume_path), os.path.abspath(cover_letter_path)

def orchestrate_pipeline(
    lever_companies: List[str],
    greenhouse_companies: List[str],
    score_threshold: int = 7,
    dry_run: bool = True,
    headless: bool = config.HEADLESS,
    location_filter: str = ""
):
    logger.info("=== Starting Job Application Automation Pipeline ===")
    
    # Initialize Job Logger
    job_logger = JobLogger()
    
    # 1. Setup attachments
    resume_path, cover_letter_path = setup_dummy_files()
    logger.info(f"Using resume path: {resume_path}")
    logger.info(f"Using cover letter path: {cover_letter_path}")

    # 2. Check OpenAI credentials
    if not config.OPENAI_API_KEY:
        logger.error("OpenAI API Key is missing. Please set OPENAI_API_KEY environment variable. Exiting.")
        return

    # 3. Initialize Agent Brain
    logger.info("Initializing Agent Brain (LLM Controller)...")
    brain = AgentBrain()

    # 4. Scrape jobs from platforms
    scraped_jobs_with_details = []
    scraper = JobScraper(headless=headless)
    scraper.start()
    
    try:
        # Scrape Lever targets
        lever_listings = []
        for company in lever_companies:
            logger.info(f"Scraping Lever listings for company: '{company}'")
            jobs = scraper.scrape_lever(company)
            lever_listings.extend(jobs)

        # Scrape Greenhouse targets
        greenhouse_listings = []
        for company in greenhouse_companies:
            logger.info(f"Scraping Greenhouse listings for company: '{company}'")
            jobs = scraper.scrape_greenhouse(company)
            greenhouse_listings.extend(jobs)
            
        all_listings = lever_listings + greenhouse_listings
        logger.info(f"Scraping phase completed. Total raw listings found: {len(all_listings)}")
        
        # Apply location filtering
        if location_filter:
            loc_lower = location_filter.lower()
            filtered_listings = []
            for j in all_listings:
                if loc_lower in j["title"].lower() or loc_lower in j["categories"].lower():
                    filtered_listings.append(j)
            all_listings = filtered_listings
            logger.info(f"Filtered listings to location: '{location_filter}'. Remaining: {len(all_listings)}")
            
        # Apply role-based pre-filtering to avoid fetching/scoring non-matching roles
        role_keywords = ["devops", "sre", "reliability", "ops", "software", "backend", "frontend", "fullstack", "python", "developer", "engineer", "intern", "trainee", "infrastructure", "qa", "automation"]
        exclude_keywords = ["manager", "lead", "head", "director", "designer", "recruiter", "analyst", "marketing", "sales", "content", "writer", "specialist", "commercial", "accountant", "legal", "hr"]
        
        filtered_roles = []
        for j in all_listings:
            title_lower = j["title"].lower()
            has_role = any(kw in title_lower for kw in role_keywords)
            is_excluded = any(kw in title_lower for kw in exclude_keywords)
            if is_excluded and any(kw in title_lower for kw in ["engineer", "developer", "sre"]):
                is_excluded = False
            if has_role and not is_excluded:
                filtered_roles.append(j)
        all_listings = filtered_roles
        logger.info(f"Filtered listings to tech/engineering roles. Remaining: {len(all_listings)}")
        
        # Fetch details while scraper browser is still active
        for idx, job in enumerate(all_listings, start=1):
            logger.info(f"Fetching details for Job {idx}/{len(all_listings)}: {job['url']}")
            details = scraper.get_job_details(job["url"])
            if details["description"]:
                job["description"] = details["description"]
                job["form_html"] = details["form_html"]
                scraped_jobs_with_details.append(job)
            else:
                logger.warning(f"Could not retrieve description for {job['title']}. Skipping...")
                
    except Exception as e:
        logger.error(f"An error occurred during scraping phase: {e}")
    finally:
        # Close the scraper browser entirely before moving to applier!
        scraper.close()

    logger.info(f"Successfully scraped details for {len(scraped_jobs_with_details)} jobs.")

    # 5. Process scoring and form mappings (Agent Brain)
    applications_to_fill = []
    for idx, job in enumerate(scraped_jobs_with_details, start=1):
        logger.info(f"\n--- Brain Analysis for Job {idx}/{len(scraped_jobs_with_details)}: '{job['title']}' at '{job['company']}' ---")
        
        # Score the job matching
        try:
            job_score = brain.score_job(job["title"], job["description"])
            import time
            time.sleep(5)  # Respect free tier rate limits (15 RPM)
            logger.info(f"LLM Match Score: {job_score.score}/10")
            logger.info(f"Reasoning: {job_score.reasoning}")
            logger.info(f"Matching Skills: {job_score.matching_skills}")
            logger.info(f"Missing Skills: {job_score.missing_skills}")
        except Exception as e:
            logger.error(f"Failed to score job using LLM: {e}")
            continue

        if job_score.score < score_threshold:
            logger.info(f"Score {job_score.score} is below threshold {score_threshold}. Skipping application.")
            continue

        # Form mapping using Brain
        if not job["form_html"]:
            logger.warning("No HTML form fields detected. Skipping applier.")
            continue

        logger.info(f"Score {job_score.score} matches criteria. Generating application form mapping...")
        try:
            form_mapping = brain.map_form_fields(job["form_html"])
            import time
            time.sleep(5)  # Respect free tier rate limits (15 RPM)
            logger.info(f"Generated mappings details:\n{form_mapping.model_dump_json(indent=2)}")
            applications_to_fill.append({
                "job": job,
                "mappings": form_mapping.mappings
            })
        except Exception as e:
            logger.error(f"Failed to generate structured form mapping: {e}")
            continue
            
    # Limit to maximum 5 applications to fill
    applications_to_fill = applications_to_fill[:5]

    # 6. Run Application filling (Applier)
    if not applications_to_fill:
        logger.info("No applications to fill. Exiting pipeline.")
    else:
        logger.info(f"\n--- Initializing Applier for {len(applications_to_fill)} applications ---")
        applier = JobApplier(headless=headless, dry_run=dry_run)
        applier.start()
        try:
            for idx, app in enumerate(applications_to_fill, start=1):
                job = app["job"]
                mappings = app["mappings"]
                logger.info(f"Filing application {idx}/{len(applications_to_fill)} for '{job['title']}' at '{job['company']}'")
                
                try:
                    start_time = time.time()
                    apply_success, screenshot_path = applier.apply(
                        url=job["url"],
                        field_mappings=mappings,
                        resume_path=resume_path,
                        cover_letter_path=cover_letter_path
                    )
                    duration = time.time() - start_time
                    status_str = "Dry Run" if dry_run else ("Success" if apply_success else "Failure")
                    
                    # Log application details to Excel database
                    job_logger.log_application(
                        company=job["company"],
                        title=job["title"],
                        url=job["url"],
                        duration=duration,
                        status=status_str,
                        screenshot_path=screenshot_path
                    )
                    
                    if apply_success:
                        logger.info(f"[SUCCESS] Form processing finished for: '{job['title']}' at '{job['company']}'")
                    else:
                        logger.error(f"[FAILURE] Application failed for: '{job['title']}'")
                except Exception as e:
                    logger.error(f"Exception during application process for {job['title']}: {e}")
        finally:
            applier.close()

    logger.info("=== Pipeline Completed ===")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Job Application Automation Bot Orchestrator")
    parser.add_argument("--lever", nargs="*", default=["lever"], help="List of Lever companies to scrape")
    parser.add_argument("--greenhouse", nargs="*", default=["reddit"], help="List of Greenhouse companies to scrape")
    parser.add_argument("--threshold", type=int, default=7, help="Matching score threshold (1-10)")
    parser.add_argument("--no-dry-run", action="store_true", help="Submit applications instead of dry-run")
    parser.add_argument("--headful", action="store_true", help="Run browser in headful mode")
    parser.add_argument("--location", default="", help="Filter jobs by location (e.g. Bangalore)")
    
    args = parser.parse_args()
    
    # Configure dry-run and headless based on args
    dry_run = not args.no_dry_run
    headless = not args.headful
    
    # Run orchestrator
    orchestrate_pipeline(
        lever_companies=args.lever,
        greenhouse_companies=args.greenhouse,
        score_threshold=args.threshold,
        dry_run=dry_run,
        headless=headless,
        location_filter=args.location
    )
