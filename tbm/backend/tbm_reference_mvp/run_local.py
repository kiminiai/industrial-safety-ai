"""Start the isolated loopback prototype; credentials stay in an operator-owned file."""
import json
import os
from pathlib import Path
from sqlalchemy.engine import URL
import uvicorn

def configure_database():
    config_path = Path(os.environ['TBM_MVP_PRIVATE_CONFIG'])
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    database=os.environ.get('TBM_MVP_DB_NAME','tbm_reference_mvp_1116')
    port=int(os.environ.get('TBM_MVP_PORT','8051'))
    if database not in ('tbm_reference_mvp_1116','tbm_reference_soak_1116_100') or port not in (8051,8053):
        raise ValueError('Explicit isolated TBM database and port required')
    os.environ['TBM_MVP_DB_URL'] = URL.create('mysql+pymysql', username='tbm_mvp', password=config['mysql_password'], host='127.0.0.1', port=3307, database=database, query={'charset':'utf8mb4'}).render_as_string(hide_password=False)

if __name__ == '__main__':
    configure_database()
    port=int(os.environ.get('TBM_MVP_PORT','8051'))
    # Do not trust X-Forwarded-For as the transport peer for identity validation.
    uvicorn.run('tbm_reference_mvp.service:factory', factory=True, host='127.0.0.1', port=port, access_log=False, proxy_headers=False)
