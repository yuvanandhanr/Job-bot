import json
import logging
from typing import List, Dict, Optional
from pydantic import BaseModel, Field
from openai import OpenAI
from bs4 import BeautifulSoup
import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ==========================================
# Pydantic Schemas for Structured LLM Output
# ==========================================

class JobScore(BaseModel):
    score: int = Field(description="A score from 1 to 10 matching how well the candidate's skills align with the job requirements. 10 is perfect alignment.")
    reasoning: str = Field(description="Brief explanation of why this score was given, referencing matching or missing skills.")
    matching_skills: List[str] = Field(description="List of technologies or skills requested in the job post that the candidate possesses.")
    missing_skills: List[str] = Field(description="List of key technologies or skills requested in the job post that the candidate does not have.")

class FormFieldMap(BaseModel):
    selector: str = Field(description="The CSS selector to identify the field. Use format: '#id_name' or 'input[name=\"field_name\"]' or 'select[name=\"field_name\"]'. Must exist in the HTML.")
    value: str = Field(description="The value to input, select, or upload. Must map strictly to data in the source of truth. For dropdowns/radios, pick the best matching value from options. For file uploads, specify 'RESUME_FILE_PATH' or 'COVER_LETTER_FILE_PATH'.")
    field_type: str = Field(description="The type of the field: 'text', 'select', 'checkbox', 'radio', 'file'.")
    option_label: Optional[str] = Field(None, description="If field_type is 'select' or 'radio', the visible text label of the selected option.")

class FormMapping(BaseModel):
    mappings: List[FormFieldMap] = Field(description="List of mapped fields for the job application form.")

class TailoredText(BaseModel):
    tailored_summary: str = Field(description="A 3-4 sentence professional summary tailored specifically for this job description, using ONLY factual details from the candidate experience.")
    cover_letter: str = Field(description="A concise, 3-paragraph cover letter tailored to the job post, referencing ONLY real projects and roles in the source of truth.")


# ==========================================
# Helper: HTML Form Preprocessor
# ==========================================

def clean_html_fields(html_content: str) -> str:
    """
    Parses verbose form HTML and returns a compressed text representation of the fields,
    reducing token count and improving mapping accuracy.
    """
    if not html_content:
        return ""
    
    soup = BeautifulSoup(html_content, "html.parser")
    cleaned_fields = []
    
    # Find all input, select, textarea elements
    form_elements = soup.find_all(["input", "select", "textarea"])
    
    for idx, elem in enumerate(form_elements):
        elem_type = elem.get("type", "").lower()
        # Skip buttons, hiddens, and metadata inputs
        if elem_type in ["hidden", "submit", "button", "image"]:
            continue
            
        elem_id = elem.get("id", "")
        elem_name = elem.get("name", "")
        placeholder = elem.get("placeholder", "")
        tag_name = elem.name
        
        # 1. Find label text by 'for' attribute
        label_text = ""
        if elem_id:
            label_elem = soup.find("label", attrs={"for": elem_id})
            if label_elem:
                label_text = label_elem.get_text(strip=True)
                
        # 2. Look for wrapper/parent label
        if not label_text:
            parent_label = elem.find_parent("label")
            if parent_label:
                label_text = parent_label.get_text(strip=True)
                
        # 3. Look for adjacent sibling/parent elements with text
        if not label_text:
            parent = elem.find_parent()
            if parent:
                label_elem = parent.find("label")
                if label_elem:
                    label_text = label_elem.get_text(strip=True)
                else:
                    sibling = elem.find_previous_sibling()
                    if sibling:
                        label_text = sibling.get_text(strip=True)
                        
        label_text = " ".join(label_text.split())
        
        # For select fields, pull options
        options = []
        if tag_name == "select":
            opt_tags = elem.find_all("option")
            for o in opt_tags:
                val = o.get("value", "")
                text = o.get_text(strip=True)
                if val or text:
                    options.append(f"Label: '{text}' (value: '{val}')")

        # Compile concise details of the element
        field_repr = f"Field #{idx}\n"
        field_repr += f"  Tag: {tag_name}\n"
        if elem_type:
            field_repr += f"  Type: {elem_type}\n"
        if elem_id:
            field_repr += f"  ID: {elem_id}\n"
        if elem_name:
            field_repr += f"  Name: {elem_name}\n"
        if placeholder:
            field_repr += f"  Placeholder: {placeholder}\n"
        if label_text:
            field_repr += f"  Label/Context: {label_text}\n"
        if options:
            field_repr += f"  Options: [{', '.join(options)}]\n"
            
        cleaned_fields.append(field_repr)
        
    return "\n---\n".join(cleaned_fields)


# ==========================================
# Brain Agent Class
# ==========================================

class AgentBrain:
    def __init__(self, candidate_data_path: str = config.CANDIDATE_DATA_PATH):
        self.candidate_data_path = candidate_data_path
        self.candidate_data = self._load_candidate_data()
        
        # Initialize OpenAI Client
        api_key = config.OPENAI_API_KEY
        if not api_key:
            logger.warning("OPENAI_API_KEY is not defined in environments. LLM operations will fail.")
        self.client = OpenAI(
            api_key=api_key,
            base_url=config.OPENAI_API_BASE if config.OPENAI_API_BASE else None
        )

    def _call_with_retry(self, fn, *args, **kwargs):
        import time
        max_retries = 5
        for attempt in range(max_retries):
            try:
                return fn(*args, **kwargs)
            except Exception as e:
                err_msg = str(e)
                retry_wait = 25
                logger.warning(f"Gemini/LLM request failed ({err_msg}). Waiting {retry_wait} seconds before retrying (Attempt {attempt+1}/{max_retries})...")
                time.sleep(retry_wait)
        return fn(*args, **kwargs)

    def _load_candidate_data(self) -> Dict:
        """Loads and returns the immutable source of truth candidate data."""
        try:
            with open(self.candidate_data_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                logger.info(f"Loaded candidate database successfully from {self.candidate_data_path}")
                return data
        except Exception as e:
            logger.error(f"Error loading candidate source of truth from {self.candidate_data_path}: {e}")
            raise

    def score_job(self, job_title: str, job_description: str) -> JobScore:
        """Scores a job description against the candidate data (Scale 1-10)."""
        logger.info(f"Scoring job: '{job_title}'")
        
        system_prompt = (
            "You are a factual job scoring system. You must analyze the job requirements and "
            "compare them against the candidate's skills and experiences from their source of truth profile. "
            "Return a score from 1-10 and structured analysis. Be objective and factual. Temperature = 0.0."
        )
        
        user_prompt = (
            f"Candidate Source of Truth:\n{json.dumps(self.candidate_data, indent=2)}\n\n"
            f"Job Title: {job_title}\n"
            f"Job Description:\n{job_description}"
        )

        def call():
            return self.client.beta.chat.completions.parse(
                model=config.MODEL_NAME,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format=JobScore,
                temperature=0.0
            )
        
        response = self._call_with_retry(call)
        return response.choices[0].message.parsed

    def map_form_fields(self, form_html: str) -> FormMapping:
        """
        Maps cleaned HTML form fields to candidate details from the source of truth database.
        Strictly prevents hallucination and targets correct CSS selectors.
        """
        logger.info("Mapping application form fields...")
        cleaned_form = clean_html_fields(form_html)
        
        system_prompt = (
            "You are a factual parsing engine. You must ONLY map data present in source_of_truth.json. "
            "Determine the target CSS selector (using ID '#id_name' or name 'input[name=\"field_name\"]') "
            "and match it with the correct candidate value. "
            "If a field asks for resume or CV, set value to 'RESUME_FILE_PATH' and field_type to 'file'. "
            "If a field asks for a cover letter, set value to 'COVER_LETTER_FILE_PATH' and field_type to 'file'. "
            "For select fields, match options carefully. Do NOT hallucinate. Temperature = 0.0."
        )
        
        user_prompt = (
            f"Candidate Source of Truth:\n{json.dumps(self.candidate_data, indent=2)}\n\n"
            f"HTML Input Fields:\n{cleaned_form}"
        )

        def call():
            return self.client.beta.chat.completions.parse(
                model=config.MODEL_NAME,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format=FormMapping,
                temperature=0.0
            )
        
        response = self._call_with_retry(call)
        return response.choices[0].message.parsed

    def tailor_application(self, job_title: str, job_description: str) -> TailoredText:
        """
        Tailors cover letters or summary answers strictly without introducing any details
        not explicitly in the source of truth profile.
        """
        logger.info(f"Generating tailored summary/cover letter for: '{job_title}'")
        
        system_prompt = (
            "You are a factual resume and application editor. You must ONLY write cover letters "
            "and professional summaries using facts present in the provided source_of_truth.json. "
            "You are strictly forbidden from hallucinating, exaggerating, or fabricating any roles, dates, "
            "skills, education, or achievements. Temperature = 0.0."
        )
        
        user_prompt = (
            f"Candidate Source of Truth:\n{json.dumps(self.candidate_data, indent=2)}\n\n"
            f"Target Job:\nTitle: {job_title}\nDescription: {job_description}"
        )

        def call():
            return self.client.beta.chat.completions.parse(
                model=config.MODEL_NAME,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                response_format=TailoredText,
                temperature=0.0
            )
        
        response = self._call_with_retry(call)
        return response.choices[0].message.parsed

# Simple verification block
if __name__ == "__main__":
    brain = AgentBrain()
    # Test html string
    sample_html = """
    <form id="application-form">
      <label for="first_name">First Name</label>
      <input type="text" id="first_name" name="first_name" required>
      <label for="last_name">Last Name</label>
      <input type="text" id="last_name" name="last_name" required>
      <label for="email">Email</label>
      <input type="email" id="email" name="email" required>
      <label for="resume">Upload Resume</label>
      <input type="file" id="resume" name="resume" required>
      <label for="gender">Gender</label>
      <select id="gender" name="gender">
         <option value="male">Male</option>
         <option value="female">Female</option>
         <option value="decline">Decline to State</option>
      </select>
    </form>
    """
    cleaned = clean_html_fields(sample_html)
    print("Cleaned Fields:")
    print(cleaned)
