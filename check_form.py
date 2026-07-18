from playwright.sync_api import sync_playwright
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

url = "https://job-boards.greenhouse.io/phonepe/jobs/7735136003"

def check():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        logger.info(f"Navigating to {url}...")
        page.goto(url, wait_until="domcontentloaded")
        
        # Check all forms on the page
        forms = page.locator("form").all()
        logger.info(f"Found {len(forms)} form elements on the page.")
        for idx, f in enumerate(forms, 1):
            f_id = f.get_attribute("id")
            f_class = f.get_attribute("class")
            logger.info(f"Form #{idx}: ID='{f_id}', Class='{f_class}'")
            
        # Check if there is an iframe
        iframes = page.locator("iframe").all()
        logger.info(f"Found {len(iframes)} iframe elements on the page.")
        for idx, iframe in enumerate(iframes, 1):
            src = iframe.get_attribute("src")
            logger.info(f"Iframe #{idx}: Src='{src}'")
            
        browser.close()

if __name__ == "__main__":
    check()
