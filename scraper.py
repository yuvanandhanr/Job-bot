import logging
import random
import time
from typing import List, Dict, Optional
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page
from playwright_stealth import Stealth
import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class JobScraper:
    def __init__(self, headless: bool = config.HEADLESS):
        self.headless = headless
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None

    def start(self):
        """Initializes Playwright, Browser, and stealth context with optional proxy config."""
        logger.info("Starting Playwright Browser...")
        self.playwright = sync_playwright().start()
        
        proxy_settings = config.get_proxy_settings()
        if proxy_settings:
            logger.info(f"Using proxy configuration: {proxy_settings.get('server')}")
        
        # Launch browser
        self.browser = self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
            ]
        )
        
        # Create context
        self.context = self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            proxy=proxy_settings,
            accept_downloads=False
        )
        
        # Enable stealth mode
        Stealth().apply_stealth_sync(self.context)
        logger.info("Browser session initialized with stealth configuration.")

    def close(self):
        """Cleans up Playwright and Browser connections."""
        logger.info("Closing browser context...")
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
        logger.info("Browser context closed.")

    def _safe_navigate(self, page: Page, url: str, retries: int = 3) -> bool:
        """Navigates to a URL safely with retries and exponential backoff."""
        for attempt in range(1, retries + 1):
            try:
                logger.info(f"Navigating to {url} (Attempt {attempt}/{retries})...")
                response = page.goto(url, timeout=config.PLAYWRIGHT_TIMEOUT, wait_until="domcontentloaded")
                if response and response.ok:
                    # Give it a second to load any dynamic scripts
                    time.sleep(random.uniform(1.0, 2.0))
                    return True
                else:
                    status = response.status if response else "No response"
                    logger.warning(f"Failed to navigate. HTTP Status: {status}")
            except Exception as e:
                logger.error(f"Navigation error on attempt {attempt}: {str(e)}")
            
            if attempt < retries:
                sleep_time = attempt * 2 + random.uniform(1, 2)
                time.sleep(sleep_time)
        return False

    def scrape_lever(self, company_name: str) -> List[Dict[str, str]]:
        """Scrapes job listings for a company from jobs.lever.co."""
        url = f"https://jobs.lever.co/{company_name}"
        page = self.context.new_page()
        jobs = []

        try:
            if not self._safe_navigate(page, url):
                logger.error(f"Could not load Lever jobs page for {company_name}")
                return jobs

            # Find all postings
            logger.info("Parsing Lever listings...")
            posting_elements = page.locator("div.posting").all()
            for element in posting_elements:
                try:
                    title_elem = element.locator("a.posting-btn-submit")
                    if title_elem.count() == 0:
                        title_elem = element.locator("h5[data-qa='posting-name']")
                    
                    link_elem = element.locator("a.posting-title")
                    
                    if link_elem.count() > 0:
                        job_url = link_elem.first.get_attribute("href")
                        title = title_elem.first.inner_text().strip() if title_elem.count() > 0 else "Unknown Title"
                        
                        # Leverage category info if present
                        categories = element.locator("span.posting-categories").inner_text().strip() if element.locator("span.posting-categories").count() > 0 else ""
                        
                        jobs.append({
                            "title": title,
                            "url": job_url,
                            "company": company_name,
                            "categories": categories,
                            "source": "lever"
                        })
                except Exception as e:
                    logger.warning(f"Error parsing single Lever job element: {e}")
            
            logger.info(f"Successfully scraped {len(jobs)} jobs from Lever for {company_name}")
        finally:
            page.close()
        return jobs

    def scrape_greenhouse(self, company_name: str) -> List[Dict[str, str]]:
        """Scrapes job listings for a company from boards.greenhouse.io."""
        url = f"https://boards.greenhouse.io/{company_name}"
        page = self.context.new_page()
        jobs = []

        try:
            if not self._safe_navigate(page, url):
                logger.error(f"Could not load Greenhouse page for {company_name}")
                return jobs

            logger.info("Parsing Greenhouse listings...")
            # Greenhouse usually lists jobs in div.opening elements or a tags targeting /company_name/jobs/xyz
            posting_elements = page.locator("div.opening a, tr.opening a").all()
            
            # If no elements are found, try fallback selectors
            if not posting_elements:
                posting_elements = page.locator("a[href*='/jobs/']").all()

            for elem in posting_elements:
                try:
                    href = elem.get_attribute("href")
                    if not href:
                        continue
                    
                    # Convert relative path to absolute
                    if href.startswith("/"):
                        job_url = f"https://boards.greenhouse.io{href}"
                    else:
                        job_url = href
                    
                    if f"greenhouse.io/{company_name}/jobs/" not in job_url:
                        # Ensure it points to the specific job page
                        continue

                    title = elem.inner_text().strip()
                    if not title:
                        continue
                    
                    # Try to extract location info from the surrounding parent element text
                    location = ""
                    try:
                        parent_text = elem.evaluate("node => node.parentElement.innerText")
                        location = parent_text.replace(title, "").replace("\n", " ").strip()
                    except Exception:
                        pass
                    
                    # Check if already added (avoid duplicates due to multiple nested selectors)
                    if not any(j["url"] == job_url for j in jobs):
                        jobs.append({
                            "title": title,
                            "url": job_url,
                            "company": company_name,
                            "categories": location,
                            "source": "greenhouse"
                        })
                except Exception as e:
                    logger.warning(f"Error parsing single Greenhouse element: {e}")
            
            logger.info(f"Successfully scraped {len(jobs)} jobs from Greenhouse for {company_name}")
        finally:
            page.close()
        return jobs

    def get_job_details(self, url: str) -> Dict[str, str]:
        """
        Navigates to a job application URL and extracts the job description text and raw HTML of form elements.
        """
        page = self.context.new_page()
        details = {"description": "", "form_html": "", "url": url}

        try:
            if not self._safe_navigate(page, url):
                logger.error(f"Could not navigate to job detail page: {url}")
                return details

            # Handle description extraction
            description_text = ""
            if "lever.co" in url:
                # Lever standard layout
                desc_elem = page.locator("div.section.page-centered:has(h3)")
                if desc_elem.count() > 0:
                    description_text = "\n".join([el.inner_text() for el in desc_elem.all()])
                else:
                    description_text = page.locator("body").inner_text()
                
                # Fetch application form inputs if any
                form_locator = page.locator("form#application-form")
                if form_locator.count() > 0:
                    details["form_html"] = form_locator.inner_html()

            elif "greenhouse.io" in url:
                # Greenhouse standard layout
                desc_elem = page.locator("div#content")
                if desc_elem.count() > 0:
                    description_text = desc_elem.inner_text()
                else:
                    description_text = page.locator("body").inner_text()
                
                # Fetch application form inputs if any
                form_locator = page.locator("form#application_form")
                if form_locator.count() > 0:
                    details["form_html"] = form_locator.inner_html()
            else:
                # Generic page extraction fallback
                description_text = page.locator("body").inner_text()
                # Grab generic forms
                form_locator = page.locator("form")
                if form_locator.count() > 0:
                    details["form_html"] = form_locator.first.inner_html()

            details["description"] = description_text.strip()
            logger.info(f"Extracted job details for {url} successfully. Description len: {len(details['description'])}")
        except Exception as e:
            logger.error(f"Error extracting job details from {url}: {e}")
        finally:
            page.close()
        
        return details

# Simple execution test block
if __name__ == "__main__":
    scraper = JobScraper(headless=False)
    scraper.start()
    try:
        # Example scrape
        jobs = scraper.scrape_lever("lever") # scraper company on lever
        print(f"Scraped {len(jobs)} jobs. Top 3:")
        for j in jobs[:3]:
            print(j)
    finally:
        scraper.close()
