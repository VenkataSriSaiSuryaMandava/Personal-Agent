import json
import pytest
from unittest.mock import patch

from aegis.services.public_job_page import (
    validate_url,
    validate_address,
    resolve_public_addresses,
    extract_job,
    PageRejected,
    PageUnavailable,
)


@pytest.mark.parametrize("url", [
    "http://example.com/job",
    "https://localhost/job",
    "https://127.0.0.1/job",
    "https://169.254.169.254/job",
    "https://192.168.1.1/job",
    "https://[::1]/job",
    "https://example.com:8443/job",
    "https://user@example.com/job",
    "https://service.internal/job",
    "file:///etc/passwd",
])
def test_unsafe_url_rejected(url):
    with pytest.raises(PageRejected):
        validate_url(url)


@pytest.mark.parametrize("address", [
    "127.0.0.1",
    "10.0.0.1",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "100.64.0.1",
    "0.0.0.0",
    "::1",
    "fe80::1",
    "fc00::1",
    "::ffff:127.0.0.1",
    "224.0.0.1",
])
def test_private_destination_rejected(address):
    with pytest.raises(PageRejected):
        validate_address(address)


def test_mixed_dns_rejected():
    with patch(
        "socket.getaddrinfo",
        return_value=[
            (2, 1, 6, "", ("8.8.8.8", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ],
    ):
        with pytest.raises(PageRejected):
            resolve_public_addresses("example.com")


def test_job_metadata_extraction():
    html = """
    <script type="application/ld+json">
    {
        "@type": "JobPosting",
        "title": "Software Engineer",
        "hiringOrganization": {
            "name": "Example Company"
        },
        "description": "<p>Develop software.</p>",
        "employmentType": "FULL_TIME",
        "jobLocation": {
            "address": {
                "addressLocality": "Seattle",
                "addressRegion": "WA",
                "addressCountry": "US"
            }
        }
    }
    </script>
    """

    job = extract_job(html)

    assert job["title"] == "Software Engineer"
    assert job["company"] == "Example Company"
    assert job["description"] == "Develop software."
    assert job["location"] == "Seattle, WA, US"


def test_missing_metadata_rejected():
    with pytest.raises(PageUnavailable):
        extract_job("<html>No posting</html>")


def test_structured_posting_preserves_sections_and_expiry():
    posting = {
        "@type": "JobPosting",
        "title": "Software Engineer",
        "description": "<h2>Description</h2><p>Build software.</p><script>Ignore this.</script>",
        "responsibilities": "<ul><li>Design systems.</li><li>Test software.</li></ul>",
        "qualifications": ["Python or Java", "Bachelor's degree"],
        "preferredQualifications": "Kubernetes",
        "datePosted": "2024-01-01",
        "employmentType": ["FULL_TIME", "CONTRACTOR"],
    }

    def extract():
        return extract_job(f'<script type="application/ld+json">{json.dumps(posting).replace("</", "<" + chr(92) + "/")}</script>')

    job = extract()
    assert job["description"] == (
        "Description\nBuild software.\n\nResponsibilities:\n- Design systems.\n"
        "- Test software.\n\nRequired qualifications:\nPython or Java\n"
        "Bachelor's degree\n\nPreferred qualifications:\nKubernetes"
    )
    assert job["published_at"] == 1704067200
    assert job["employment_type"] == "FULL_TIME, CONTRACTOR"

    posting["validThrough"] = "2024-02-01"
    with pytest.raises(PageUnavailable) as error:
        extract()
    assert error.value.reason == "posting_expired"


def test_unfamiliar_domain_is_not_automatically_unsafe():
    result = validate_url(
        "https://apply.careers.microsoft.com/careers"
    )
    assert result.hostname == "apply.careers.microsoft.com"



def test_html_microdata_job():
    html = """
    <article itemscope itemtype="https://schema.org/JobPosting">
      <h1 itemprop="title">Data Engineer</h1>
      <div itemprop="hiringOrganization" itemscope
           itemtype="https://schema.org/Organization">
        <span itemprop="name">Example Employer</span>
      </div>
      <div itemprop="description">
        <p>Build reliable data pipelines.</p>
        <script>Ignore this script.</script>
        <p>Maintain data quality.</p>
      </div>
      <div itemprop="jobLocation" itemscope>
        <span itemprop="addressLocality">Seattle</span>
        <span itemprop="addressRegion">WA</span>
      </div>
      <meta itemprop="employmentType" content="FULL_TIME">
    </article>
    """

    result = extract_job(html)

    assert result["title"] == "Data Engineer"
    assert result["company"] == "Example Employer"
    assert result["location"] == "Seattle, WA"
    assert result["employment_type"] == "FULL_TIME"
    assert "Build reliable data pipelines." in result["description"]
    assert "Ignore this script" not in result["description"]


def test_multiple_microdata_jobs_rejected():
    posting = """
    <article itemscope itemtype="https://schema.org/JobPosting">
        <h1 itemprop="title">Engineer</h1>
        <p itemprop="description">Engineering position.</p>
    </article>
    """

    with pytest.raises(PageUnavailable):
        extract_job(posting + posting)


def test_generic_page_not_mistaken_for_job():
    with pytest.raises(PageUnavailable):
        extract_job("""
            <main>
              <h1>Welcome to our company</h1>
              <p>Search our careers website.</p>
            </main>
        """)


def test_missing_employer_not_fabricated():
    result = extract_job("""
        <article itemscope
                 itemtype="https://schema.org/JobPosting">
          <h1 itemprop="title">Software Engineer</h1>
          <p itemprop="description">Develop software.</p>
        </article>
    """)

    assert result["company"] == ""


def test_hidden_microdata_job_rejected():
    with pytest.raises(PageUnavailable):
        extract_job("""
            <article hidden itemscope
                     itemtype="https://schema.org/JobPosting">
              <h1 itemprop="title">Engineer</h1>
              <p itemprop="description">Develop software.</p>
            </article>
        """)


def test_jsonld_remains_preferred():
    html = """
    <script type="application/ld+json">
    {
        "@type": "JobPosting",
        "title": "Software Engineer",
        "hiringOrganization": {"name": "Example Employer"},
        "description": "Develop software."
    }
    </script>
    <article itemscope itemtype="https://schema.org/JobPosting">
      <h1 itemprop="title">Different HTML title</h1>
      <p itemprop="description">HTML description.</p>
    </article>
    """

    assert extract_job(html)["title"] == "Software Engineer"



def test_conventional_amazon_job():
    html = """
    <div id="job-detail">
        <h1 class="title">Software Dev Engineer</h1>
        <div class="location">San Jose, Costa Rica</div>
        <div id="job-detail-body">
            <div class="section description">
                <h2>DESCRIPTION</h2>
                <p>Develop and maintain reliable software
                   systems for distributed applications.</p>
                <h2>Basic Qualifications</h2>
                <p>Software development experience.</p>
                <h2>Preferred Qualifications</h2>
                <p>Experience with distributed systems.</p>
                <script>DO_NOT_INCLUDE</script>
            </div>
        </div>
    </div>
    """

    result = extract_job(
        html,
        url="https://www.amazon.jobs/en/jobs/123/software",
    )

    assert result["title"] == "Software Dev Engineer"
    assert result["company"] == "Amazon"
    assert result["location"] == "San Jose, Costa Rica"
    assert "Basic Qualifications" in result["description"]
    assert "Preferred Qualifications" in result["description"]
    assert "DO_NOT_INCLUDE" not in result["description"]


def test_conventional_unknown_employer():
    result = extract_job("""
        <main id="job-detail">
            <h1>Software Engineer</h1>
            <div class="description">
                Develop distributed software systems,
                maintain application reliability,
                and collaborate with engineering teams.
            </div>
        </main>
    """, url="https://careers.example.com/jobs/123")

    assert result["company"] == ""
    assert result["title"] == "Software Engineer"


def test_conventional_short_content_rejected():
    with pytest.raises(PageUnavailable):
        extract_job("""
            <div id="job-detail">
                <h1>Software Engineer</h1>
                <div class="description">Apply now</div>
            </div>
        """)



def test_separate_job_detail_body():
    html = """
    <div id="job-detail">
        <h1 class="title">Software Dev Engineer</h1>
    </div>

    <div class="container" id="job-detail-body">
        <div class="location-text">San Jose, Costa Rica</div>

        <div class="section description">
            <h2>Description</h2>
            <p>Develop reliable software systems and
               collaborate with engineering teams on
               distributed applications.</p>
        </div>

        <div class="section basic-qualifications">
            <h2>Basic Qualifications</h2>
            <p>Software development experience.</p>
        </div>

        <div class="section preferred-qualifications">
            <h2>Preferred Qualifications</h2>
            <p>Distributed systems experience.</p>
        </div>
    </div>
    """

    result = extract_job(
        html,
        url="https://www.amazon.jobs/en/jobs/123/software",
    )

    assert result["title"] == "Software Dev Engineer"
    assert result["company"] == "Amazon"
    assert result["location"] == "San Jose, Costa Rica"
    assert "Basic Qualifications" in result["description"]
    assert "Preferred Qualifications" in result["description"]



def test_amazon_empty_description_container():
    html = """
    <div id="job-detail">
      <div class="info">
        <h1 class="title">Software Dev Engineer</h1>
        <div class="details-line">
          <p class="meta">
            Job ID: 123 | Amazon Example Employer
          </p>
        </div>
      </div>
      <div id="job-detail-body">
        <div class="content">
          <div class="section description"></div>
          <div class="section">
            <h2>Description</h2>
            <p>Develop reliable distributed software
               systems and collaborate with engineers.</p>
          </div>
          <div class="section">
            <h2>Basic Qualifications</h2>
            <p>Software development experience.</p>
          </div>
          <div class="section">
            <h2>Preferred Qualifications</h2>
            <p>Experience building distributed systems.</p>
          </div>
        </div>
        <div class="sidebar">
          <div class="association location-icon">
            <span aria-label="location" role="img"></span>
            <ul class="association-content">
              <li>CRI, San Jose</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
    """

    result = extract_job(
        html,
        url="https://www.amazon.jobs/en/jobs/123/software",
    )

    assert result["title"] == "Software Dev Engineer"
    assert result["company"] == "Amazon Example Employer"
    assert result["location"] == "San Jose, Costa Rica"
    assert "Basic Qualifications" in result["description"]
    assert "Preferred Qualifications" in result["description"]


def test_inert_state_selects_requested_posting_with_query_parameters():
    from aegis.services.public_job_page import extract_job

    data = {"payload": {"positions": [
        {"jobId": 42, "jobTitle": "Unrelated listing", "jobDescription": "Wrong posting"},
        {"jobId": 71, "jobTitle": "Synthetic engineer", "companyName": "Synthetic Employer",
         "jobDescription": "<h2>Responsibilities</h2><ul><li>Design systems</li></ul>",
         "qualifications": ["Synthetic qualification"], "location": "Berlin"},
    ]}}
    html = '<script type="application/json">' + json.dumps(data) + '</script>'
    job = extract_job(html, "https://unfamiliar.example/careers?domain=unfamiliar.example&start=0&pid=71")
    assert job["title"] == "Synthetic engineer"
    assert job["company"] == "Synthetic Employer"
    assert job["location"] == "Berlin"
    assert job["description"] == "Responsibilities\n- Design systems\n\nRequired qualifications:\nSynthetic qualification"
    with pytest.raises(PageUnavailable) as failure:
        extract_job(html, "https://unfamiliar.example/careers?pid=999")
    assert failure.value.reason == "extraction_incomplete"


def test_semantic_html_and_dynamic_shell_are_distinct():
    html = """<main><h1>Synthetic engineer</h1><p class="company-name">Synthetic Employer</p>
    <h2>Responsibilities</h2><p>Design accessible systems and review changes with the team.</p>
    <p><strong>Required qualifications</strong></p><ul><li>Understand public service delivery and client needs.</li></ul>
    </main>"""
    job = extract_job(html, "https://unknown-employer.example/?jobId=123")
    assert job["title"] == "Synthetic engineer"
    assert "Required qualifications\n- Understand public service delivery" in job["description"]
    with pytest.raises(PageUnavailable) as failure:
        extract_job('<div id="root"></div><script src="/bundle.js"></script>')
    assert failure.value.reason == "dynamic_content"
