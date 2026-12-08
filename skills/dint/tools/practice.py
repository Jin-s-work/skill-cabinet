"""Read a public synthetic writing prompt and its worked paragraph locally."""
import argparse
import json
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[1] / 'examples'

def main():
    projects = json.loads((SAMPLES / 'workshop/projects.json').read_text(encoding='utf-8'))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', choices=['book', *projects])
    parser.add_argument('question', help='decision, team (or mail for book)')
    args = parser.parse_args()
    if args.project == 'book':
        samples = json.loads((SAMPLES / 'writing-desk.json').read_text(encoding='utf-8'))
    else:
        project = projects[args.project]
        samples = [dict(q, id=key, note=project['note']) for key, q in project['questions'].items()]
    for sample in samples:
        if sample['id'] == args.question:
            print(json.dumps(sample, ensure_ascii=False, indent=2))
            return
    parser.error('available questions: ' + ', '.join(sample['id'] for sample in samples))

if __name__ == '__main__':
    main()
