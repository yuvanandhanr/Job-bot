import os
import logging
from datetime import datetime
from urllib.parse import urlparse
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class JobLogger:
    def __init__(self, filename: str = "job_applications_log.xlsx"):
        self.filename = filename
        self.headers = [
            "Timestamp", 
            "Company", 
            "Job Title", 
            "Role ID", 
            "Career URL", 
            "Duration (sec)", 
            "Status", 
            "Screenshot Path"
        ]
        self._ensure_workbook_exists()

    def _ensure_workbook_exists(self):
        """Creates the Excel workbook with styled headers if it does not already exist."""
        if not os.path.exists(self.filename):
            logger.info(f"Creating a new job application log file: {self.filename}")
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Applications Log"
            
            # Write headers
            ws.append(self.headers)
            
            # Format headers
            self._style_headers(ws)
            self._adjust_column_widths(ws)
            
            wb.save(self.filename)
            wb.close()

    def _style_headers(self, ws):
        """Applies premium formatting (bold text, background fill, alignment) to the header row."""
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid") # Dark Blue Accent
        center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
        
        # Gridline borders
        thin_border = Border(
            left=Side(style="thin", color="D9D9D9"),
            right=Side(style="thin", color="D9D9D9"),
            top=Side(style="thin", color="D9D9D9"),
            bottom=Side(style="medium", color="000000")
        )

        for col_idx in range(1, len(self.headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align
            cell.border = thin_border
        
        ws.row_dimensions[1].height = 25

    def _adjust_column_widths(self, ws):
        """Auto-adjusts the width of the columns based on their content length."""
        for col in ws.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                val_str = str(cell.value or "")
                if len(val_str) > max_len:
                    max_len = len(val_str)
            # Add a little padding to the width
            ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    def extract_role_id(self, url: str) -> str:
        """Parses the job posting URL to extract the unique vacancy or role ID."""
        try:
            parsed = urlparse(url)
            path = parsed.path.strip("/")
            
            # If Greenhouse: boards.greenhouse.io/company/jobs/123456
            if "greenhouse.io" in url and "jobs/" in path:
                parts = path.split("jobs/")
                if len(parts) > 1:
                    return parts[1].split("/")[0]
            
            # If Lever: jobs.lever.co/company/abc-123-xyz
            if "lever.co" in url:
                parts = path.split("/")
                if len(parts) > 1:
                    return parts[1]

            # Fallback for generic URLs: return the last path component
            parts = path.split("/")
            if parts:
                return parts[-1]
        except Exception:
            pass
        return "N/A"

    def log_application(
        self, 
        company: str, 
        title: str, 
        url: str, 
        duration: float, 
        status: str, 
        screenshot_path: str = ""
    ):
        """Appends a styled application record to the Excel log file."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        role_id = self.extract_role_id(url)
        duration_rounded = round(duration, 2)
        
        row_data = [
            timestamp,
            company,
            title,
            role_id,
            url,
            duration_rounded,
            status,
            screenshot_path
        ]
        
        try:
            wb = openpyxl.load_workbook(self.filename)
            ws = wb.active
            
            ws.append(row_data)
            
            # Format the newly added row
            new_row_idx = ws.max_row
            
            thin_border = Border(
                left=Side(style="thin", color="F2F2F2"),
                right=Side(style="thin", color="F2F2F2"),
                top=Side(style="thin", color="F2F2F2"),
                bottom=Side(style="thin", color="F2F2F2")
            )
            
            # Styling status cells (green for success, red for failure, yellow for dry run)
            status_fill = None
            if "success" in status.lower():
                status_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid") # Light Green
            elif "fail" in status.lower() or "error" in status.lower():
                status_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid") # Light Red
            else:
                status_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid") # Light Yellow

            for col_idx in range(1, len(row_data) + 1):
                cell = ws.cell(row=new_row_idx, column=col_idx)
                cell.font = Font(name="Calibri", size=10)
                cell.border = thin_border
                cell.alignment = Alignment(vertical="center")
                
                # Apply special fill to status column
                if col_idx == 7: # Status column is index 7
                    cell.fill = status_fill
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx in [1, 4, 6]: # Center Timestamp, Role ID, Duration
                    cell.alignment = Alignment(horizontal="center", vertical="center")

            # Adjust formatting height
            ws.row_dimensions[new_row_idx].height = 20
            
            # Update columns sizes based on new data
            self._adjust_column_widths(ws)
            
            wb.save(self.filename)
            wb.close()
            logger.info(f"Successfully logged application in Excel spreadsheet for '{title}' at '{company}'")
        except Exception as e:
            logger.error(f"Error writing application data to Excel: {e}")
