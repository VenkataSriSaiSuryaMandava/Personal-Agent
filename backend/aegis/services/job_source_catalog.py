"""Curated discovery candidates and supported access methods.

Catalog inclusion does not authorize automated network access.
Only the active provider registry controls network transport.
"""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    category: str
    website: str
    access: str
    provider: str = ""
    board: str = ""
    limitation: str = ""


_ENTRIES = (
    # Existing employer feeds.
    CatalogEntry(
        "Stripe", "fintech",
        "https://stripe.com/jobs",
        "supported", "greenhouse", "stripe",
    ),
    CatalogEntry(
        "Discord", "technology",
        "https://discord.com/careers",
        "supported", "greenhouse", "discord",
    ),
    CatalogEntry(
        "Palantir", "technology",
        "https://www.palantir.com/careers/",
        "supported", "lever", "palantir",
    ),
    CatalogEntry(
        "Wealthfront", "fintech",
        "https://www.wealthfront.com/careers",
        "supported", "lever", "wealthfront",
    ),
    CatalogEntry(
        "Ashby", "startup",
        "https://www.ashbyhq.com/careers",
        "supported", "ashby", "ashby",
    ),

    # AI employer candidates.
    CatalogEntry(
        "OpenAI", "artificial_intelligence",
        "https://openai.com/careers/",
        "limited", "ashby", "openai",
        "Board exceeds current response budget",
    ),
    CatalogEntry(
        "Anthropic", "artificial_intelligence",
        "https://www.anthropic.com/careers",
        "supported", "greenhouse", "anthropic",
        "Metadata-only retrieval; descriptions unavailable",
    ),
    CatalogEntry(
        "Databricks", "artificial_intelligence",
        "https://www.databricks.com/company/careers",
        "supported", "greenhouse", "databricks",
        "Metadata-only retrieval; descriptions unavailable",
    ),
    CatalogEntry(
        "xAI", "artificial_intelligence",
        "https://x.ai/careers",
        "manual",
    ),
    CatalogEntry(
        "Google DeepMind", "artificial_intelligence",
        "https://deepmind.google/careers/",
        "manual",
    ),
    CatalogEntry(
        "Perplexity", "artificial_intelligence",
        "https://www.perplexity.ai/careers",
        "manual",
    ),

    # Large employer career portals.
    CatalogEntry(
        "Amazon", "big_tech",
        "https://www.amazon.jobs/",
        "manual",
    ),
    CatalogEntry(
        "Google", "big_tech",
        "https://www.google.com/about/careers/applications/",
        "manual",
    ),
    CatalogEntry(
        "Microsoft", "big_tech",
        "https://careers.microsoft.com/",
        "manual",
    ),
    CatalogEntry(
        "Apple", "big_tech",
        "https://jobs.apple.com/",
        "manual",
    ),
    CatalogEntry(
        "Meta", "big_tech",
        "https://www.metacareers.com/",
        "manual",
    ),
    CatalogEntry(
        "NVIDIA", "big_tech",
        "https://www.nvidia.com/en-us/about-nvidia/careers/",
        "manual",
    ),
    CatalogEntry(
        "Netflix", "technology",
        "https://jobs.netflix.com/",
        "manual",
    ),
    CatalogEntry(
        "Uber", "technology",
        "https://www.uber.com/us/en/careers/",
        "manual",
    ),
    CatalogEntry(
        "Airbnb", "technology",
        "https://careers.airbnb.com/",
        "manual",
    ),

    # Startup ecosystems.
    CatalogEntry(
        "YC Work at a Startup", "startup",
        "https://www.workatastartup.com/",
        "manual",
        limitation="Authorized automated access pending",
    ),
    CatalogEntry(
        "Wellfound", "startup",
        "https://wellfound.com/jobs",
        "manual",
        limitation="Authorized automated access pending",
    ),
    CatalogEntry(
        "Techstars", "startup",
        "https://www.techstars.com/",
        "manual",
    ),
    CatalogEntry(
        "Built In", "startup",
        "https://builtin.com/jobs",
        "manual",
    ),

    # Remote marketplaces.
    CatalogEntry(
        "Remote OK", "remote",
        "https://remoteok.com/",
        "supported", "remoteok", "remote",
        "Owner only; recent listings, hourly refresh limit",
    ),
    CatalogEntry(
        "We Work Remotely", "remote",
        "https://weworkremotely.com/",
        "manual", "wwr", "remote",
        "Automated retrieval pending usage clarification",
    ),
    CatalogEntry(
        "Remotive", "remote",
        "https://remotive.com/",
        "manual",
        limitation="API redistribution conditions under review",
    ),
    CatalogEntry(
        "Jobicy", "remote",
        "https://jobicy.com/",
        "supported", "jobicy", "remote",
        "Owner only; recent listings, hourly refresh limit",
    ),

    # Early career.
    CatalogEntry(
        "Handshake", "early_career",
        "https://joinhandshake.com/",
        "manual",
    ),
    CatalogEntry(
        "Simplify", "early_career",
        "https://simplify.jobs/",
        "manual",
    ),

    # General employment.
    CatalogEntry(
        "LinkedIn Jobs", "general",
        "https://www.linkedin.com/jobs/",
        "manual",
    ),
    CatalogEntry(
        "Indeed", "general",
        "https://www.indeed.com/",
        "manual",
    ),
    CatalogEntry(
        "Glassdoor", "general",
        "https://www.glassdoor.com/",
        "manual",
    ),
    CatalogEntry(
        "USAJOBS", "government",
        "https://www.usajobs.gov/",
        "manual",
        limitation="API credentials require separate integration",
    ),

    # Enterprise and semiconductor employers.
    CatalogEntry(
        "Salesforce", "enterprise",
        "https://careers.salesforce.com/",
        "manual",
    ),
    CatalogEntry(
        "Oracle", "enterprise",
        "https://www.oracle.com/careers/",
        "manual",
    ),
    CatalogEntry(
        "IBM", "enterprise",
        "https://www.ibm.com/careers",
        "manual",
    ),
    CatalogEntry(
        "SAP", "enterprise",
        "https://jobs.sap.com/",
        "manual",
    ),
    CatalogEntry(
        "Adobe", "enterprise",
        "https://careers.adobe.com/",
        "manual",
    ),
    CatalogEntry(
        "AMD", "semiconductor",
        "https://careers.amd.com/",
        "manual",
    ),
    CatalogEntry(
        "Intel", "semiconductor",
        "https://jobs.intel.com/",
        "manual",
    ),
    CatalogEntry(
        "Qualcomm", "semiconductor",
        "https://careers.qualcomm.com/",
        "manual",
    ),

    # Finance.
    CatalogEntry(
        "Robinhood", "fintech",
        "https://careers.robinhood.com/",
        "manual",
    ),
    CatalogEntry(
        "PayPal", "fintech",
        "https://careers.pypl.com/",
        "manual",
    ),
    CatalogEntry(
        "Visa", "fintech",
        "https://corporate.visa.com/en/careers.html",
        "manual",
    ),
    CatalogEntry(
        "JPMorgan Chase", "banking",
        "https://careers.jpmorgan.com/",
        "manual",
    ),
    CatalogEntry(
        "Goldman Sachs", "banking",
        "https://www.goldmansachs.com/careers/",
        "manual",
    ),
    CatalogEntry(
        "Morgan Stanley", "banking",
        "https://www.morganstanley.com/careers",
        "manual",
    ),

    # Consulting.
    CatalogEntry(
        "Deloitte", "consulting",
        "https://www.deloitte.com/",
        "manual",
    ),
    CatalogEntry(
        "Accenture", "consulting",
        "https://www.accenture.com/us-en/careers",
        "manual",
    ),
    CatalogEntry(
        "PwC", "consulting",
        "https://www.pwc.com/us/en/careers.html",
        "manual",
    ),
    CatalogEntry(
        "EY", "consulting",
        "https://www.ey.com/en_us/careers",
        "manual",
    ),
    CatalogEntry(
        "KPMG", "consulting",
        "https://www.kpmgcareers.com/",
        "manual",
    ),
)


CATALOG = MappingProxyType({
    entry.name: entry for entry in _ENTRIES
})

if len(CATALOG) != len(_ENTRIES):
    raise RuntimeError("Duplicate catalog entry")


def list_catalog():
    from dataclasses import asdict

    return [
        asdict(entry)
        for entry in CATALOG.values()
    ]
