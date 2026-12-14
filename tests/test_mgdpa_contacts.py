from __future__ import annotations

from lib.mgdpa.contacts import extract_emails_from_html, pick_best_email


def test_extract_emails_prefers_data_practices_address() -> None:
    html = """
    <html><body>
      <a href="mailto:info@co.example.mn.us">Info</a>
      <p>Contact the responsible authority at datapractices@co.example.mn.us</p>
    </body></html>
    """
    emails = extract_emails_from_html(html)
    assert pick_best_email(emails) == "datapractices@co.example.mn.us"
