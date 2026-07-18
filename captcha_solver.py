import time
import logging
from urllib.parse import urlparse, parse_qs
from typing import Dict, Optional
import httpx
from playwright.sync_api import Page
import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class CaptchaSolver:
    def __init__(self, api_key: str = config.CAPTCHA_SOLVER_API_KEY):
        self.api_key = api_key
        self.client = httpx.Client(timeout=30.0)

    def detect_captcha(self, page: Page) -> Optional[Dict[str, str]]:
        """
        Inspects the page DOM and inside iframes to extract the CAPTCHA type and sitekey.
        Returns:
            Dict containing {"type": "recaptcha"|"hcaptcha"|"turnstile", "sitekey": str} or None.
        """
        # 1. Search directly in DOM attributes (e.g. elements with data-sitekey)
        selectors_with_sitekey = [
            ".g-recaptcha[data-sitekey]",
            ".h-captcha[data-sitekey]",
            "[data-sitekey]"
        ]
        
        for sel in selectors_with_sitekey:
            try:
                locator = page.locator(sel)
                if locator.count() > 0:
                    for i in range(locator.count()):
                        elem = locator.nth(i)
                        sitekey = elem.get_attribute("data-sitekey")
                        if sitekey:
                            class_name = elem.get_attribute("class") or ""
                            id_name = elem.get_attribute("id") or ""
                            
                            if "h-captcha" in class_name or "hcaptcha" in id_name:
                                return {"type": "hcaptcha", "sitekey": sitekey}
                            elif "turnstile" in class_name or "cf-turnstile" in id_name:
                                return {"type": "turnstile", "sitekey": sitekey}
                            else:
                                # Default to recaptcha
                                return {"type": "recaptcha", "sitekey": sitekey}
            except Exception as e:
                logger.warning(f"Error checking selector {sel} in DOM: {e}")

        # 2. Check iframe URLs (standard way CAPTCHAs are embedded)
        try:
            iframes = page.locator("iframe").all()
            for iframe in iframes:
                src = iframe.get_attribute("src") or ""
                if not src:
                    continue
                
                parsed = urlparse(src)
                params = parse_qs(parsed.query)

                # Check Google reCAPTCHA iframe
                if "recaptcha" in src and "k" in params:
                    return {"type": "recaptcha", "sitekey": params["k"][0]}

                # Check hCaptcha iframe
                if "hcaptcha" in src and "sitekey" in params:
                    return {"type": "hcaptcha", "sitekey": params["sitekey"][0]}
                
                # Check Turnstile iframe
                if "turnstile" in src and "sitekey" in params:
                    return {"type": "turnstile", "sitekey": params["sitekey"][0]}
        except Exception as e:
            logger.warning(f"Error checking iframe sources: {e}")

        return None

    def solve_captcha(self, page_url: str, captcha_type: str, sitekey: str) -> Optional[str]:
        """
        Sends the CAPTCHA sitekey and page URL to 2Captcha API, polls for completion,
        and returns the verification token.
        """
        if not self.api_key:
            logger.error("CAPTCHA_SOLVER_API_KEY is not configured. Cannot solve automatically.")
            return None

        method_mapping = {
            "recaptcha": "userrecaptcha",
            "hcaptcha": "hcaptcha",
            "turnstile": "turnstile"
        }
        
        method = method_mapping.get(captcha_type)
        if not method:
            logger.error(f"Unsupported CAPTCHA type: {captcha_type}")
            return None

        logger.info(f"Submitting {captcha_type} to 2Captcha (sitekey: {sitekey})...")
        
        # 2Captcha submission payload
        in_url = "https://2captcha.com/in.php"
        payload = {
            "key": self.api_key,
            "method": method,
            "googlekey" if captcha_type == "recaptcha" else "sitekey": sitekey,
            "pageurl": page_url,
            "json": 1
        }
        
        try:
            response = self.client.post(in_url, data=payload)
            response_json = response.json()
            
            if response_json.get("status") != 1:
                logger.error(f"2Captcha submission failed: {response_json.get('request')}")
                return None
                
            request_id = response_json.get("request")
            logger.info(f"CAPTCHA task submitted successfully. Task ID: {request_id}. Polling for resolution...")
            
            # Poll for the solved token
            res_url = "https://2captcha.com/res.php"
            poll_params = {
                "key": self.api_key,
                "action": "get",
                "id": request_id,
                "json": 1
            }
            
            start_time = time.time()
            max_wait_seconds = 120
            poll_interval = 5
            
            while time.time() - start_time < max_wait_seconds:
                time.sleep(poll_interval)
                logger.info("Polling 2Captcha for solution token...")
                
                res_response = self.client.get(res_url, params=poll_params)
                res_json = res_response.json()
                
                status = res_json.get("status")
                request_val = res_json.get("request")
                
                if status == 1:
                    logger.info("CAPTCHA solved successfully by 2Captcha!")
                    return request_val
                elif request_val == "CAPCHA_NOT_READY":
                    continue
                else:
                    logger.error(f"2Captcha returned error status: {request_val}")
                    return None
                    
            logger.error("CAPTCHA solving timed out on 2Captcha.")
            return None
            
        except Exception as e:
            logger.error(f"Exception during 2Captcha transaction: {e}")
            return None
