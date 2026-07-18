import logging
from scraper import JobScraper

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# List of target companies with operations in Bangalore
greenhouse_companies = ["razorpay", "cred", "groww", "phonepe", "zepto", "cleartax", "inmobi", "simpl"]
lever_companies = ["lever", "juspay", "hotstar", "atlassian"]

def scan():
    scraper = JobScraper(headless=True)
    scraper.start()
    
    matching_jobs = []
    
    try:
        # Scrape Greenhouse
        for company in greenhouse_companies:
            logger.info(f"Scanning Greenhouse board for {company}...")
            jobs = scraper.scrape_greenhouse(company)
            for j in jobs:
                title_lower = j["title"].lower()
                cat_lower = j["categories"].lower()
                # Check for software engineer / devops / backend in Bangalore/Bengaluru
                if ("bangalore" in cat_lower or "bengaluru" in cat_lower or "remote" in cat_lower or "bangalore" in title_lower or "bengaluru" in title_lower):
                    if any(role in title_lower for role in ["devops", "software", "backend", "python", "engineer", "intern", "developer"]):
                        matching_jobs.append(j)
                        
        # Scrape Lever
        for company in lever_companies:
            logger.info(f"Scanning Lever board for {company}...")
            jobs = scraper.scrape_lever(company)
            for j in jobs:
                title_lower = j["title"].lower()
                cat_lower = j["categories"].lower()
                if ("bangalore" in cat_lower or "bengaluru" in cat_lower or "remote" in cat_lower or "bangalore" in title_lower or "bengaluru" in title_lower):
                    if any(role in title_lower for role in ["devops", "software", "backend", "python", "engineer", "intern", "developer"]):
                        matching_jobs.append(j)
                        
    finally:
        scraper.close()
        
    print(f"\nFound {len(matching_jobs)} matching Bangalore jobs:")
    for idx, job in enumerate(matching_jobs, 1):
        print(f"{idx}. {job['company']} - {job['title']} ({job['categories']}) -> {job['url']}")

if __name__ == "__main__":
    scan()
