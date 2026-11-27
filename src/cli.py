# src > cli.py // @toblobs // 27.11.26
# for (rankington)

import argparse
import json
import os
from pathlib import Path

from .core import Store, DomainError
from .scheduling import schedule

def main():
    
    parser = argparse.ArgumentParser(description = "rankington")
    parser.add_argument("--db", default = "data/badminton.sqlite3")
    
    sub = parser.add_subparsers(dest = "command", required = True)
    
    players = sub.add_parser("add-players")
    players.add_argument("names", nargs = "+")
    
    imp = sub.add_parser("import")
    imp.add_argument("week")
    imp.add_argument("csv", type = Path)
    
    imp.add_argument("--preview", action = "store_true")
    imp.add_argument("--replace", action = "store_true")
    imp.add_argument("--expected-revision", type = int)
    
    rerate = sub.add_parser("rerate")
    rerate.add_argument("--preview", action = "store_true")
    
    replay = sub.add_parser('rerate')
    replay.add_argument('--preview', action = 'store_true')
    
    replay.add_argument('--model-id')
    replay.add_argument('--expected-revision', type = int)
    
    board = sub.add_parser('leaderboard')
    board.add_argument('--format',choices = ['doubles', 'singles'], default = 'doubles')
    
    board.add_argument('--week')
    board.add_argument('--sort', choices = ['competition', 'skill'], default = 'competition')
    
    backup = sub.add_parser('backup')
    backup.add_argument('destination')
    
    args = parser.parse_args()
    db = Store(args.db)
    
    try:
        
        db = Store(args.db)
        
        if args.command == 'add-players': result = [db.create_player(n, actor = 'cli') for n in args.names]
        
        elif args.command == 'import': result = db.import_week(args.week, args.csv.read_text(encoding = 'utf-8-sig'), args.preview, args.replace, actor = 'cli', expected_revision = args.expected_revision)
        
        elif args.command == 'rerate':
            if not args.preview and args.expected_revision is None: raise DomainError('Use --preview first, then --expected-revision from the result')
            result = db.rerate(args.preview, args.model_id, args.expected_revision, 'cli')
        
        elif args.command == 'backup': result = db.backup(args.destination)
        
        elif args.command == 'models': result = db.models()
        
        elif args.command == 'runs': result = db.runs()
        
        else: result = db.leaderboard(args.week, args.format, args.sort)
        
        print(json.dumps(result, indent = 2))
        
    except DomainError as exc: parser.exit(1, f'Error: {exc}\n')

if __name__ == "__main__": main()
