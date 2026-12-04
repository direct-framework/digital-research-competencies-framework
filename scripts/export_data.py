"""
Export DIRECT framework data tables to CSV files.
Usage:
    python3 export_data.py --base-url "https://directframework.com" --output-dir "./exports"
"""

import getpass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)

EXPORT_MODELS = (
    ("competency_domain", "/admin/main/competencydomain/"),
    ("competency", "/admin/main/competency/"),
    ("skill", "/admin/main/skill/"),
    ("provider", "/admin/main/provider/"),
    ("learning_resource", "/admin/main/learningresource/"),
    ("skill_level", "/admin/main/skilllevel/"),
    ("tool_language_methodology", "/admin/main/toollanguagemethodology/"),
)


class ExportForm(HTMLParser):
    """Parse a DIRECT webapp data model export form.

    Collects the form action, hidden fields, CSRF token, data field checkboxes,
    and export file format dropdown options as (encoded value, visible label) pairs.
    """    
    
    def __init__(self):
        """Initialise empty form and file export format options."""

        super().__init__()

        # CSRF token required when the form is submitted.
        self.csrf = None
        # URL from the form's action attribute.
        self.action = None
        # Hidden form fields, stored as name-to-value pairs.
        self.fields = {}
        # Names of data field checkboxes - all of which need to be selected for export.
        self.data_field_checkboxes = []
        # Export file format choices as (encoded value, displayed label) pairs.
        self.export_format_options = []

        # Export file format option currently being parsed.
        # None means the parser is not currently inside an <option>.
        # An empty string is a valid option value, as with the "---" placeholder.
        self._option_value = None
        self._option_label = ""

    def handle_starttag(self, tag, attrs):
        """Collect form fields and begin collecting each file format dropdown option."""

        attrs = dict(attrs)

        if tag == "form":
            self.action = attrs.get("action")

        if tag == "input":
            name = attrs.get("name")
            kind = attrs.get("type", "text").lower()
            value = attrs.get("value", "")

            if kind == "hidden" and name:
                self.fields[name] = value
                if name == "csrfmiddlewaretoken":
                    self.csrf = value

            if kind == "checkbox" and name:
                self.data_field_checkboxes.append(name)

        elif tag == "option":
            self._option_value = attrs.get("value", "")
            self._option_label = ""

    def handle_data(self, data):
        """Append text found inside the current export file format dropdown option."""
        if self._option_value is not None:
            self._option_label += data

    def handle_endtag(self, tag):
        """Save the current export file format dropdown option when its closing tag is reached."""
        
        if tag == "option" and self._option_value is not None:
            self.export_format_options.append(
                (self._option_value, self._option_label.strip())
            )
            self._option_value = None
            self._option_label = ""


def validate_url(base_url):
    base_url = base_url.rstrip("/") + "/"
    parsed = urlparse(base_url)

    if parsed.username or parsed.password:
        raise RuntimeError("Do not place credentials in the URL.")

    # if parsed.scheme != "https":
    #     raise RuntimeError("Only HTTPS URLs are allowed.")

    # if parsed.hostname != "directframework.com":
    #     raise RuntimeError("The hostname must be directframework.com.")

    return base_url


def logout(session, base_url):
    """Flush Django's server-side authenticated session.

    Sends a CSRF-protected POST to the app's logout endpoint using the
    cookies held by the requests session. If the CSRF cookie is missing or
    the request fails, prints a warning and returns; it does not raise the
    request error.

    Args:
        session: Authenticated ``requests.Session`` containing the Django
            session and CSRF cookies.
        base_url: Validated base URL of the Django app.
    """

    csrf = session.cookies.get("csrftoken")
    if not csrf:
        logger.warning("No CSRF token; server logout was not attempted.")
        return

    logout_url = urljoin(base_url, "/accounts/logout/")
    try:
        response = session.post(
            logout_url,
            data={"csrfmiddlewaretoken": csrf},
            headers={"Referer": logout_url},
            timeout=(10, 30),
            allow_redirects=False,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        logger.exception("Server logout failed.")

def export_model(session, base_url, model_name, model_url, output_dir):
    """Export a data model's records/data to a CSV file.

    Fetches that model's export data form (which requires admin access), 
    finds the CSV export file format option on the form, 
    selects all data field checkboxes, submits the form, 
    verifies that the response is CSV, 
    and writes it to ``output_dir/<model_name>.csv``.

    Args:
        session: Authenticated ``requests.Session`` used for the admin requests.
        base_url: Validated base URL of the Django webapp.
        model_name: Model label used in error messages and the output filename.
        model_url: Admin changelist path for the model, such as
            ``/admin/main/competency/``. The export path is formed by appending
            ``export/``.
        output_dir: Directory where the CSV file will be written.

    Raises:
        requests.RequestException: If an HTTP request fails.
        RuntimeError: If the session is unauthenticated, the form has no CSRF
            token or CSV option, or the response is not a CSV export.
        OSError: If the output file cannot be written.
    """

    export_url = urljoin(base_url, model_url.rstrip("/") + "/export/")
    page = session.get(export_url, timeout=(10, 30))
    page.raise_for_status()

    if "/admin/login/" in page.url:
        raise RuntimeError(f"Session is not authenticated for {model_name}.")

    form = ExportForm()
    form.feed(page.text)

    csrf = form.csrf or session.cookies.get("csrftoken")
    if not csrf:
        raise RuntimeError(
            f"Could not obtain export CSRF token for {model_name}."
        )

    csv_format = None
    for value, label in form.export_format_options:
        if label.lower() == "csv":
            csv_format = value
            break

    if csv_format is None:
        raise RuntimeError(
            f"The export form for {model_name} does not offer CSV."
        )

    data = dict(form.fields)
    data.update(
        {
            "resource": "0",
            "format": csv_format,
            "csrfmiddlewaretoken": csrf,
        }
    )
    for checkbox in form.data_field_checkboxes:
        data[checkbox] = "on"

    export_action = urljoin(export_url, form.action or export_url)
    response = session.post(
        export_action,
        data=data,
        headers={"Referer": export_url},
        timeout=(10, 120),
        allow_redirects=True,
    )
    response.raise_for_status()

    if "/admin/login/" in response.url:
        raise RuntimeError(f"Session expired while exporting {model_name}.")

    content_type = response.headers.get("Content-Type", "").lower()
    disposition = response.headers.get("Content-Disposition", "").lower()

    if (
        "text/csv" not in content_type
        and "application/csv" not in content_type
        and ".csv" not in disposition
    ):
        raise RuntimeError(
            f"Export for {model_name} data model did not return CSV "
            f"(HTTP {response.status_code}, {content_type})."
        )

    output_path = output_dir / f"{model_name}.csv"
    with open(output_path, "wb") as output:
        output.write(response.content)

    logger.info("Export for %s data model saved to: %s", model_name, output_path)

def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output-dir", default="exports")
    args = parser.parse_args()

    try:
        base_url = validate_url(args.base_url)
        output_dir = Path(args.output_dir).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
    except (RuntimeError, OSError) as error:
        logger.exception("Failed to create output directory: %s", error)
        return 2

    username = getpass.getpass("Username: ")
    password = getpass.getpass("Password: ")
    logged_in = False
    current_model = "login"

    try:
        with requests.Session() as session:
            try:
                login_url = urljoin(base_url, "/admin/login/")
                login_page = session.get(login_url, timeout=(10, 30))
                login_page.raise_for_status()

                csrf = session.cookies.get("csrftoken")
                if not csrf:
                    raise RuntimeError("Could not obtain login CSRF token.")

                login_response = session.post(
                    login_url,
                    data={
                        "username": username,
                        "password": password,
                        "next": "/admin/",
                        "csrfmiddlewaretoken": csrf,
                    },
                    headers={"Referer": login_url},
                    timeout=(10, 30),
                    allow_redirects=True,
                )
                login_response.raise_for_status()

                if "/admin/login/" in login_response.url:
                    raise RuntimeError("Admin authentication failed.")

                logged_in = True

                for model_name, model_url in EXPORT_MODELS:
                    current_model = model_name
                    export_model(
                        session,
                        base_url,
                        model_name,
                        model_url,
                        output_dir,
                    )
            finally:
                if logged_in:
                    logout(session, base_url)
                session.cookies.clear()

    except requests.RequestException as error:
        logger.exception("Network error during handling model %s", current_model)
        return 1
    except (RuntimeError, OSError) as error:
        logger.exception("Export failed during handling model %s", current_model)
        return 1
    finally:
        # Best effort to clear credentials from memory.
        username = ""
        password = ""

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
