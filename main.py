# main.py // @toblobs // 27.11.26
# for (rankington)

import os
from dotenv import dotenv_values
import sys
import shutil
from pathlib import Path

root = Path(__file__).resolve().parent
path = root / "data" / "badminton.sqlite3"

sys.path.insert(0, str(root))

if not path.exists():
    
    source = root / 'data/badminton.sqlite3'
    
    if source.exists():
        
        import sqlite3
        with sqlite3.connect(f'file:{source}?mode=ro', uri = True) as src,sqlite3.connect(path) as dst: src.backup(dst)
    
    else:
        
        from src.store import Store
         
        store = Store(path) # type: ignore
    
os.environ['BADMINTON_DB'] = str(path)
os.environ['RANKINGTON_PREVIEW'] = '1'
os.environ['BADMINTON_ADMIN_KEY'] = dotenv_values(".env")["BADMINTON_ADMIN_KEY"]
os.environ.pop('BADMINTON_ADMIN_KEYS', None)

import uvicorn
import argparse
 
parser = argparse.ArgumentParser()

parser.add_argument('--port', type = int, default = int(os.getenv('PORT','3000')))
parser.add_argument('--host', default = '127.0.0.1')

args, _ = parser.parse_known_args()

uvicorn.run('src.api:app', host = args.host, port = args.port)

