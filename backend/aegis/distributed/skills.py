"""Only reviewed, packaged workflows may select the pinned MCP contract."""
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from aegis.distributed.context_mcp import NAME

SKILLS = MappingProxyType({
    'company-research': ('1.0.0', 'research.company_summary', 'd8764532ef36a4ec579403882244e91cb3668487feebb324331c98fb2702a5c2'),
    'research-catalog': ('1.0.0', 'research.catalog', 'd6659cc44c2c4b66091db93ebe06c2f157aa948b8073eb5796cc00f6221b895d'),
    'career-catalog': ('1.0.0', 'career.catalog', 'ca4c520778348c5716a71c828cf204566405ca8e9663072365cac9b46981ce89'),
    'career-assessment': ('1.0.0', 'career.match', '0f31fb234353294e1bbbf844472fa7750421db2b6ce2e63df206a6e8ed3639e4'),
    'assistant-planning': ('1.0.0', 'assistant.plan', '8d63a07160f2b2606c06129b3cd59529824de5ca62ca447a670c64457acaf9b0'),
    'assistant-catalog': ('1.0.0', 'assistant.catalog', '87e2683defcbf0e20afd75eaf0590663beb19e5c65b404b84212ccab719cb0e1'),
    'context-assembly': ('1.0.0', NAME, '46687eeef84b88333314f1009765a0e1aa6043a73623ecb2f4f8fa988f7305b0'),
    'memory-context': ('1.0.0', NAME, 'ac8c74ef24d9a2d93a990688289ddd8041b566c9c897b5f0fa760150ff8c57ec'),
})


def reviewed_tool(skill):
    version, tool, digest = SKILLS[skill]
    raw = Path(__file__).with_name('skills').joinpath(skill, 'SKILL.md').read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError('Unreviewed skill')
    _, header, body = raw.decode().split('---', 2)
    metadata = dict(line.split(': ', 1) for line in header.strip().splitlines())
    if (metadata['name'] != skill or metadata['version'] != version
            or not metadata['description'] or f'`{tool}`' not in body):
        raise ValueError('Invalid skill')
    return tool
