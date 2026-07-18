import logging
import random
import time
from typing import List, Dict, Optional, Tuple
from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page, Locator
from playwright_stealth import Stealth
import config
from agent_brain import FormFieldMap

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

from captcha_solver import CaptchaSolver

class JobApplier:
    def __init__(self, headless: bool = config.HEADLESS, dry_run: bool = True):
        self.headless = headless
        self.dry_run = dry_run
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.solver = CaptchaSolver()

    def start(self):
        """Launches the stealth browser context."""
        logger.info("Starting Applier Browser...")
        self.playwright = sync_playwright().start()
        proxy_settings = config.get_proxy_settings()
        
        self.browser = self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
            ]
        )
        
        self.context = self.browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            proxy=proxy_settings,
            accept_downloads=False
        )
        
        Stealth().apply_stealth_sync(self.context)
        logger.info("Applier Browser context initialized with stealth configurations.")

    def close(self):
        """Closes the browser session."""
        logger.info("Closing Applier browser context...")
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()
        logger.info("Applier browser context closed.")

    def check_for_captcha(self, page: Page) -> bool:
        """
        Inspects the DOM and page content to detect CAPTCHA gates 
        (reCAPTCHA, hCaptcha, Cloudflare Turnstile, etc.).
        """
        captcha_selectors = [
            "iframe[src*='recaptcha']",
            "iframe[src*='hcaptcha']",
            "iframe[src*='cloudflare']",
            "iframe[src*='turnstile']",
            ".g-recaptcha",
            ".h-captcha",
            "#challenge-form",
            "#cf-turnstile-wrapper",
            "iframe[title*='challenge']"
        ]
        
        for sel in captcha_selectors:
            try:
                if page.locator(sel).count() > 0:
                    logger.warning(f"Detected CAPTCHA iframe or selector: {sel}")
                    return True
            except Exception:
                pass
                
        # Check for visible verification texts
        page_text = page.content().lower()
        captcha_texts = [
            "verify you are human",
            "security check",
            "captcha",
            "please solve the challenge",
            "cloudflare verification"
        ]
        for text in captcha_texts:
            if text in page_text:
                logger.warning(f"Detected CAPTCHA text patterns: '{text}'")
                return True
                
        return False

    def handle_captcha_pause(self, page: Page):
        """Attempts to solve the CAPTCHA automatically, and falls back to manual pause if needed."""
        logger.warning("!!! CAPTCHA / SECURITY GATE DETECTED !!!")
        
        # 1. Try to auto-solve if API key is present
        if config.CAPTCHA_SOLVER_API_KEY:
            logger.info("Attempting automatic CAPTCHA solving...")
            try:
                captcha_info = self.solver.detect_captcha(page)
                if captcha_info:
                    logger.info(f"Detected CAPTCHA: {captcha_info}")
                    token = self.solver.solve_captcha(page.url, captcha_info["type"], captcha_info["sitekey"])
                    if token:
                        logger.info("Injecting CAPTCHA solution token...")
                        # Standard inject scripts
                        if captcha_info["type"] == "recaptcha":
                            page.evaluate(f"""
                                document.querySelectorAll('[name="g-recaptcha-response"], #g-recaptcha-response').forEach(el => el.value = "{token}");
                            """)
                        elif captcha_info["type"] == "hcaptcha":
                            page.evaluate(f"""
                                document.querySelectorAll('[name="h-captcha-response"]').forEach(el => el.value = "{token}");
                            """)
                        elif captcha_info["type"] == "turnstile":
                            page.evaluate(f"""
                                document.querySelectorAll('[name="cf-turnstile-response"]').forEach(el => el.value = "{token}");
                            """)
                            
                        # Fire callbacks if present
                        callback_attr = page.locator("[data-callback]").first
                        if callback_attr.count() > 0:
                            callback_func = callback_attr.get_attribute("data-callback")
                            if callback_func:
                                logger.info(f"Triggering CAPTCHA callback function: {callback_func}")
                                page.evaluate(f"window.{callback_func}('{token}')")
                                
                        logger.info("CAPTCHA bypass injected successfully.")
                        return # Success! Skip manual pause
                    else:
                        logger.error("Auto-solving failed. Falling back to manual solver...")
                else:
                    logger.warning("Could not auto-extract sitekey from DOM. Falling back to manual solver...")
            except Exception as e:
                logger.error(f"Error during automatic solving process: {e}. Falling back to manual...")
        else:
            logger.info("No CAPTCHA_SOLVER_API_KEY configured. Falling back to manual verification.")

        # 2. Fallback to manual pause
        logger.error("Execution is paused. Please solve the CAPTCHA directly in the headful browser.")
        logger.error("If running in headless mode, you must relaunch the bot with HEADLESS=false.")
        
        if self.headless:
            raise RuntimeError("CAPTCHA detected in HEADLESS mode. Cannot solve manually. Exiting applier.")
        
        # Flash the console input to wait for manual resolution
        input("\n[CAPTCHA ALERT] Please solve the CAPTCHA in the browser window.\nOnce solved, press [Enter] here to resume application: ")
        logger.info("Resuming execution...")

    def fill_form_field(self, page: Page, field: FormFieldMap, resume_path: str, cover_letter_path: Optional[str] = None):
        """Interacts with a single form field using human-like delays."""
        selector = field.selector
        field_type = field.field_type
        value = field.value
        
        # Handle file paths replacements
        if value == "RESUME_FILE_PATH":
            value = resume_path
        elif value == "COVER_LETTER_FILE_PATH":
            value = cover_letter_path or ""
            if not value:
                logger.info(f"Skipping cover letter upload for {selector} as no path was provided.")
                return

        # 3-5 seconds randomized human-like delay before interaction
        delay = random.uniform(3.0, 5.0)
        logger.info(f"Waiting {delay:.2f} seconds before interacting with selector: {selector}")
        time.sleep(delay)

        # Locate the element
        locator = page.locator(selector)
        if locator.count() == 0:
            logger.warning(f"Selector '{selector}' not found on the page. Skipping...")
            return

        locator = locator.first
        
        # Scroll elements into viewport to avoid visibility errors
        try:
            locator.scroll_into_view_if_needed(timeout=5000)
        except Exception as e:
            logger.warning(f"Failed to scroll element '{selector}' into view: {e}")

        # Human-like click/type behavior
        if field_type == "file":
            logger.info(f"Uploading file '{value}' to selector: {selector}")
            locator.set_input_files(value)
        
        elif field_type == "text":
            logger.info(f"Focusing and typing into text field: {selector}")
            locator.click()
            # Clear existing text just in case
            locator.fill("")
            # Type sequentially with 50ms-150ms delays per character
            char_delay = random.randint(50, 150)
            locator.press_sequentially(value, delay=char_delay)
            
        elif field_type == "select":
            logger.info(f"Selecting option from dropdown: {selector}")
            # Try matching by value or text label
            try:
                if field.option_label:
                    locator.select_option(label=field.option_label)
                else:
                    locator.select_option(value=value)
            except Exception as e:
                logger.warning(f"Could not select option via label/value direct: {e}. Trying simple select value.")
                locator.select_option(value=value)
                
        elif field_type in ["radio", "checkbox"]:
            logger.info(f"Selecting option radio/checkbox: {selector}")
            # For radios or checkboxes, ensure we click the appropriate element
            # If the value is a boolean/string representation of checking
            if str(value).lower() in ["true", "yes", "1", "on"]:
                if not locator.is_checked():
                    locator.click()
            elif str(value).lower() in ["false", "no", "0", "off"]:
                if locator.is_checked():
                    locator.click()
            else:
                # Direct click selection if the selector is the option itself
                locator.click()

    def apply(self, url: str, field_mappings: List[FormFieldMap], resume_path: str, cover_letter_path: Optional[str] = None) -> Tuple[bool, str]:
        """
        Navigates to a job listing, checks for CAPTCHAs, loops through mapping configurations
        to fill fields, and handles submission or dry run visual output.
        """
        page = self.context.new_page()
        success = False
        
        try:
            logger.info(f"Opening application form: {url}")
            page.goto(url, timeout=config.PLAYWRIGHT_TIMEOUT)
            
            # Initial CAPTCHA Gate check
            if self.check_for_captcha(page):
                self.handle_captcha_pause(page)

            # Fill each field
            for mapping in field_mappings:
                # Dynamic check in case CAPTCHA loaded during form execution
                if self.check_for_captcha(page):
                    self.handle_captcha_pause(page)
                
                try:
                    self.fill_form_field(page, mapping, resume_path, cover_letter_path)
                except Exception as e:
                    logger.error(f"Error filling field '{mapping.selector}': {e}")

            # Capture form screenshot for record keeping
            screenshot_path = f"screenshot_{int(time.time())}.png"
            page.screenshot(path=screenshot_path)
            logger.info(f"Form filling completed. Screenshot saved to {screenshot_path}")

            if self.dry_run:
                logger.info("[DRY RUN ACTIVE] Skipping form submission. Form is filled. Exiting applier.")
                success = True
            else:
                logger.info("Attempting form submission...")
                # Search for submit buttons
                submit_selectors = [
                    "button[type='submit']",
                    "input[type='submit']",
                    "#submit-button",
                    "#submit-btn"
                ]
                submit_clicked = False
                for btn_sel in submit_selectors:
                    btn = page.locator(btn_sel)
                    if btn.count() > 0:
                        logger.info(f"Clicking submit button matching: {btn_sel}")
                        btn.first.click()
                        submit_clicked = True
                        break
                
                if not submit_clicked:
                    # Generic fallback if no standard selector found, click any button that has "submit" or "apply" text
                    btn = page.locator("button:has-text('Submit'), button:has-text('Apply'), input[value='Submit']")
                    if btn.count() > 0:
                        logger.info("Clicking fallback submit button by text.")
                        btn.first.click()
                        submit_clicked = True
                
                if submit_clicked:
                    # Wait for navigation or successful response
                    time.sleep(random.uniform(5.0, 7.0))
                    # Take success screenshot
                    submit_screenshot_path = f"submit_result_{int(time.time())}.png"
                    page.screenshot(path=submit_screenshot_path)
                    logger.info("Application submitted successfully.")
                    success = True
                    screenshot_path = submit_screenshot_path
                else:
                    logger.error("Could not find suitable submit button on form. Form remains filled.")
                    success = False

        except Exception as e:
            logger.error(f"Applier run failed for {url}: {e}")
            success = False
            screenshot_path = ""
        finally:
            page.close()
            
        return success, screenshot_path
