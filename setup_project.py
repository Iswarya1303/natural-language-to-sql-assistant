import json
import sys
import shutil
import subprocess
import os
from pathlib import Path
from database import ensure_database, Database
from llm import Ollama, config

if sys.version_info < (3,12):
    raise SystemExit('Use Python 3.12 or newer (3.12 recommended).')
path = ensure_database()
db = Database(path)
print('Database size:', round(db.path.stat().st_size / 1024**2,2),'MiB')
discounts = db.execute('SELECT MIN(Discount), MAX(Discount) FROM "Order Details"')
if discounts.status != 'SUCCESS' or not discounts.rows or any(v is None or not 0 <= v <= 1 for v in discounts.rows[0]):
    raise SystemExit('Cannot verify decimal discount convention; check dataset before using revenue queries.')
print('Discount range:', discounts.rows[0])
metadata = db.metadata()
Path('results').mkdir(exist_ok=True)
Path('results/database_metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
print('Database tables:', metadata['table_counts'])
print('SHA256:', metadata['database_sha256'])
for sql in ['SELECT COUNT(*) FROM Customers', 'SELECT * FROM FakeTable', 'DELETE FROM Customers']:
    r = db.execute(sql)
    print(r.status, sql, r.message)
try:
    model = Ollama()
    try:
        match = model.check()
    except RuntimeError as exc:
        if 'Model missing.' not in str(exc):
            raise
        executable = shutil.which('ollama')
        if not executable and os.environ.get('LOCALAPPDATA'):
            fallback = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Ollama' / 'ollama.exe'
            if fallback.exists():
                executable = str(fallback)
        if not executable:
            raise RuntimeError('Ollama CLI not found. Install Ollama and reopen VS Code.')
        print('Downloading model:', model.model, flush=True)
        subprocess.run([executable, 'pull', model.model], check=True)
        match = model.check()
    print('Installed model:',model.model, match.get('details',{}))
except RuntimeError as exc:
    raise SystemExit(str(exc))
print('SETUP COMPLETE. Run the app or evaluation.')
