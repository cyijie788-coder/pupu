"""Assemble the theme into each workspace's existing, allow-listed stylesheet."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'app/src/ui'
BRAND = ROOT / 'branding'
MARKER = '/* pupu workbench */'
sheets = (
    'extraction/assets/dual-recording.css',
    'agent_workspace/assets/archive.css',
    'model_settings/assets/settings.css',
    'assets/approved_workspaces/collection/embedded.css',
    'assets/approved_workspaces/comments/tasks.css',
    'assets/approved_workspaces/live/embedded.css',
    'assets/approved_workspaces/settings/embedded.css',
)
for sheet in sheets:
    path = UI / sheet
    original = path.read_text().partition(MARKER)[0].rstrip()
    style = (BRAND / 'workspace.css').read_text()
    if sheet.startswith('extraction/'):
        style += (BRAND / 'extraction.css').read_text()
    path.write_text(original + '\n\n' + style)

assets = UI / 'agent_workspace/assets'
manifest = assets / 'build-manifest.json'
data = json.loads(manifest.read_text())
entry = data['assets']['archive.css']
css = (assets / 'archive.css').read_bytes()
entry.update(bytes=len(css), sha256=hashlib.sha256(css).hexdigest())
manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
