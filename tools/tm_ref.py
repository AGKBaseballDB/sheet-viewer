#!/usr/bin/env python3
"""トラックマンの比べる相手（プロ・社会人・独立の平均）を作る。

  python3 -I tools/tm_ref.py --lab ベースボールラボ測定DB.xlsx --npb NPB投球プロット.xlsx --out tm_ref.json [--db baseball.sqlite]

- ラボの測定DB：選手マスタのカテゴリー（プロ・NPB＝プロ、社会人、独立・BCL＝独立）と TMID で Trackmandata の投球を分ける。
  男子だけ（性別が「女」・所属に「女子」「草野球」は外す）。ウォームアップ・球種なしは外す。
- NPBの投球プロット：プロに足す（球速・回転数・縦変化・横変化だけ。投げ手はストレートの横変化の向きで決める）。
  球種：FB＝ストレート、SY（シュート）・SK（シンカー）＝ツーシーム、CT＝カットボール、SL＝スライダー、CB＝カーブ、CH＝チェンジアップ、F＝フォーク。
- 球種・投げ手・項目ごとに、投手1人ずつの平均（3球以上）を出し、プロ・社会人・独立の全員を1人1票で平均する（＝プロ・社会人・独立の合計の平均）。
  球数の多い投手に引っぱられないように1人1票にしている。カテゴリーごとの人数も出力に残す。
- 最高球速の平均は、ラボの計測で「投手・日ごとの最速」を投手ごとに平均してから全員で平均（NPBは日付がないので使わない）。
- 名前などの個人の情報は出力に入れない（平均と球数だけ）。--db を付けると settings の tm_ref に書き込む。
"""
import sys, json, argparse, collections, datetime
import openpyxl

MPH, INCM, FTCM, FTM = 1.609344, 2.54, 30.48, 0.3048
CAT = {'プロ': 'プロ', 'NPB': 'プロ', '社会人': '社会人', '独立': '独立', 'BCL': '独立'}
CATS = ['プロ', '社会人', '独立']
TM_PT = {'fastball': 'ストレート', 'fourseamfastball': 'ストレート', 'fourseam': 'ストレート', 'twoseamfastball': 'ツーシーム', 'twoseam': 'ツーシーム',
         'sinker': 'ツーシーム', 'cutter': 'カットボール', 'slider': 'スライダー', 'sweeper': 'スイーパー', 'curveball': 'カーブ', 'changeup': 'チェンジアップ',
         'splitter': 'フォーク', 'forkball': 'フォーク'}
NPB_PT = {'FB': 'ストレート', 'SY': 'ツーシーム', 'SK': 'ツーシーム', 'CT': 'カットボール', 'SL': 'スライダー', 'CB': 'カーブ', 'CH': 'チェンジアップ', 'F': 'フォーク'}
KEYS = ['spd', 'spin', 'eff', 'ivb', 'hb', 'relH', 'relS', 'ext', 'vaa']
MIN_P = 3  # 投手1人の平均に使う最低の球数


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def low(s):
    return ''.join(ch for ch in str(s or '') if ch not in ' _-').lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lab', required=True)
    ap.add_argument('--npb', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--db')
    a = ap.parse_args()
    # vals[hand][type][key][(cat,pitcher)] -> list
    vals = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(list))))
    daymax = collections.defaultdict(dict)  # hand -> {(cat,pid,date): max}
    src = collections.Counter()

    wb = openpyxl.load_workbook(a.lab, read_only=True, data_only=True)
    rows = list(wb['選手マスタ'].iter_rows(values_only=True)); h = list(rows[0])
    ic, io, it, isx = h.index('カテゴリー'), h.index('所属'), h.index('TMID'), h.index('性別')
    cat = {}
    for r in rows[1:]:
        c = CAT.get(str(r[ic] or '').strip())
        if not c or r[it] in (None, ''): continue
        if str(r[isx] or '').strip() == '女' or any(w in str(r[io] or '') for w in ('女子', '草野球')): continue
        cat.setdefault(str(r[it]).strip(), c)  # 最初の行のカテゴリー
    ws = wb['Trackmandata']; itr = ws.iter_rows(values_only=True); th = list(next(itr)); C = {k: i for i, k in enumerate(th)}
    for r in itr:
        if not r: continue
        pid = r[C['PitcherId']]
        c = cat.get(str(int(pid)) if isinstance(pid, float) else str(pid).strip()) if pid not in (None, '') else None
        if not c: continue
        if 'warm' in str(r[C['PitchSession']] or '').lower(): continue
        t = TM_PT.get(low(r[C['TaggedPitchType']]))
        if not t: continue
        hd = 'L' if str(r[C['PitcherThrows']] or '').lower().startswith('l') else 'R'
        g = lambda k: num(r[C[k]])
        v = {'spd': g('RelSpeed'), 'spin': g('SpinRate'), 'eff': g('SpinAxis3dSpinEfficiency'), 'ivb': g('InducedVertBreak'), 'hb': g('HorzBreak'),
             'relH': g('RelHeight'), 'relS': g('RelSide'), 'ext': g('Extension'), 'vaa': g('VertApprAngle')}
        conv = {'spd': MPH, 'ivb': INCM, 'hb': INCM, 'relH': FTCM, 'relS': FTCM, 'ext': FTM, 'eff': 100}
        for k in KEYS:
            if v[k] is not None: vals[hd][t][k][(c, 'lab:' + str(pid))].append(v[k] * conv.get(k, 1))
        src['lab_' + c] += 1
        if v['spd'] is not None:
            d = r[C['Date']]; d = d.date().isoformat() if isinstance(d, datetime.datetime) else str(d)
            kk = (c, str(pid), d); m = daymax[hd]; m[kk] = max(m.get(kk, 0), v['spd'] * MPH)

    wb2 = openpyxl.load_workbook(a.npb, read_only=True, data_only=True)
    rows = [r for r in list(wb2['投球データ'].iter_rows(values_only=True))[1:] if r and r[2]]
    fb = collections.defaultdict(list)
    for r in rows:
        if r[2] == 'FB' and num(r[6]) is not None: fb[r[1]].append(num(r[6]))
    hand = {p: ('R' if sum(x) / len(x) > 0 else 'L') for p, x in fb.items() if x}
    for r in rows:
        t = NPB_PT.get(str(r[2]).strip()); hd = hand.get(r[1])
        if not t or not hd: continue
        for k, i in (('spd', 3), ('spin', 4), ('ivb', 5), ('hb', 6)):
            x = num(r[i])
            if x is not None: vals[hd][t][k][('プロ', 'npb:' + str(r[1]))].append(x)
        src['npb'] += 1

    out = {'label': 'プロ・社会人・独立の平均', 'made': datetime.date.today().isoformat(), 'min_pitches': MIN_P,
           'src': dict(src), 'R': {}, 'L': {}, 'maxAvg': {}}
    mean = lambda x: sum(x) / len(x)
    for hd in ('R', 'L'):
        for t, kv in vals[hd].items():
            o = {}
            for k in KEYS:
                pm = [mean(x) for x in kv[k].values() if len(x) >= MIN_P]
                if len(pm) >= 3: o[k] = round(mean(pm), 2 if k == 'ext' else 1)
                if k == 'spd': o['np'] = {c: sum(1 for (cc, _), x in kv[k].items() if cc == c and len(x) >= MIN_P) for c in CATS}
            if any(k in o for k in KEYS): out[hd][t] = o
        per = collections.defaultdict(list)
        for (c, pid, d), m in daymax[hd].items(): per[(c, pid)].append(m)
        if len(per) >= 3: out['maxAvg'][hd] = round(mean([mean(x) for x in per.values()]), 1)
        out['maxAvg']['np' + hd] = {c: sum(1 for (cc, _) in per if cc == c) for c in CATS}
    s = json.dumps(out, ensure_ascii=False)
    open(a.out, 'w', encoding='utf-8').write(s)
    if a.db:
        import sqlite3
        con = sqlite3.connect(a.db); con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('tm_ref',?)", (s,)); con.commit(); con.close()
    print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])


if __name__ == '__main__':
    main()
