#!/usr/bin/env python3
"""打撃などのレポートPDFを、DATA タブの「レポート」に入れる（2026-12-14〜）。

  python3 -I tools/add_reports.py --db <作業>/baseball.sqlite --date 2026-12-10 レポート1.pdf レポート2.pdf ...

- 1つのPDFを、ページの頭（最初の5行）に選手のフルネーム（スペースあり・なし、髙→高などもそろえる）がある
  ページは「その選手のページ」、それ以外は「チーム全体のページ」に分け、選手ごと・チーム全体ごとに1つのPDFにして
  body_docs（kind='report'）に入れる。レポートの名前（series）は1ページ目の2〜3行目の「…レポート」の行。
- 同じレポートの名前・同じ日付・同じ選手の行は入れ替え（同じPDFをもう一度入れても増えない）。
- 選手の名前は DB の players（自チーム）から。公開すると deploy.sh が docs/<id>.enc（ページ画像）と .pdf.enc を作る。
"""
import sys, io, re, argparse, hashlib, sqlite3, unicodedata, datetime, subprocess, tempfile, os
from pypdf import PdfReader, PdfWriter

VAR = str.maketrans({'髙': '高', '﨑': '崎', '櫻': '桜', '邊': '辺', '邉': '辺', '濵': '浜', '德': '徳'})
def nk(s): return unicodedata.normalize('NFKC', str(s or '')).translate(VAR).replace(' ', '').replace('　', '')

def page_texts(path):
    out = subprocess.run(['pdftotext', '-layout', '-enc', 'UTF-8', path, '-'], capture_output=True, check=True).stdout.decode('utf-8', 'replace')
    return out.split('\f')

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--db', required=True); ap.add_argument('--date', required=True); ap.add_argument('pdfs', nargs='+')
    a = ap.parse_args()
    con = sqlite3.connect(a.db)
    have = {r[1] for r in con.execute('pragma table_info(body_docs)')}
    for c, t in (('pages', 'INTEGER'), ('kind', 'TEXT'), ('series', 'TEXT'), ('sort', 'INTEGER')):
        if c not in have: con.execute(f'ALTER TABLE body_docs ADD COLUMN {c} {t}')
    own = (con.execute("select value from settings where key='own'").fetchone() or ['"エイジェック"'])[0].strip('"')
    names = {}
    for (k,) in con.execute('select player_key from players'):
        if k.startswith(own + '|'): names[nk(k.split('|', 1)[1])] = k.split('|', 1)[1]
    for i, path in enumerate(a.pdfs):
        rd = PdfReader(path); texts = page_texts(path)
        head0 = [l.strip() for l in texts[0].splitlines() if l.strip()]
        series = next((re.sub(r'\s+', ' ', l) for l in head0[:4] if 'レポート' in l and '｜' not in l), os.path.basename(path))
        groups = {}  # who -> [page indexes]
        for pi in range(len(rd.pages)):
            lines = [l.strip() for l in (texts[pi] if pi < len(texts) else '').splitlines() if l.strip()][:5]
            hd = nk(' '.join(lines))
            who = next((names[k] for k in sorted(names, key=len, reverse=True) if k and k in hd), None)
            if who and 'チーム全体' not in ' '.join(lines[:3]): groups.setdefault(who, []).append(pi)
            else: groups.setdefault('__team', []).append(pi)
        for who, pis in groups.items():
            w = PdfWriter()
            for pi in pis: w.add_page(rd.pages[pi])
            w.add_metadata({'/Title': f'{series}（{"チーム全体" if who == "__team" else who}）'})
            b = io.BytesIO(); w.write(b); buf = b.getvalue()
            sha = hashlib.sha256(buf).hexdigest(); did = sha[:20]
            con.execute("DELETE FROM body_docs WHERE kind='report' AND series=? AND doc_date=? AND player_name=?", (series, a.date, who))
            fn = f'{series}_{"チーム全体" if who == "__team" else who}_{a.date.replace("-", "")}.pdf'.replace(' ', '')
            con.execute('INSERT OR REPLACE INTO body_docs(doc_id,player_name,doc_date,title,file_name,source_path,bytes,sha256,pdf,imported_at,pages,kind,series,sort) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (did, who, a.date, series, fn, os.path.basename(path), len(buf), sha, buf, datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), len(pis), 'report', series, i))
            print(f'{series} / {"チーム全体" if who == "__team" else who}: {len(pis)}ページ（{[p + 1 for p in pis]}）')
    con.commit()

if __name__ == '__main__':
    main()
