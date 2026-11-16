"""Start the isolated loopback prototype; credentials stay in an operator-owned file."""
import json
import os
from pathlib import Path
from sqlalchemy.engine import URL
import uvicorn

if __name__ == '__main__':
    config_path = Path(os.environ['TBM_MVP_PRIVATE_CONFIG'])
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    os.environ['TBM_MVP_DB_URL'] = URL.create('mysql+pymysql', username='tbm_mvp', password=config['mysql_password'], host='127.0.0.1', port=3307, database='tbm_reference_mvp_1116', query={'charset':'utf8mb4'}).render_as_string(hide_password=False)
    # Do not trust X-Forwarded-For as the transport peer for identity validation.
    uvicorn.run('tbm_reference_mvp.service:factory', factory=True, host='127.0.0.1', port=8051, access_log=False, proxy_headers=False)
