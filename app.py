# -*- coding: utf-8 -*-
"""43CP PVF dashboard. Run: streamlit run app.py. No external AI. Optional server-side manual review storage."""
import re, io, unicodedata, hashlib, json, datetime as dt
import numpy as np
import pandas as pd

APP_VERSION='V55.0'
REMARK='產線備註說明'; DATE='生產日期'; MIN='停機時間(分)'
NORMAL='一般訂單'; MULTI='多PASS訂單'; UNKNOWN='未確認'
A='改善前'; B='改善後'; C='全面改善後'
REQUIRED=['線別',DATE,MIN,REMARK]
CN={'一':1,'二':2,'兩':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}
NUM=r'[一二兩三四五六七八九十]|\d{1,2}'
ORD=re.compile(rf'第\s*({NUM})\s*次|(?<![A-Z0-9])試(?:塗)?\s*([1-9]\d?)\s*(?=[:：(（\s])',re.I)
ORDER=re.compile(r'訂單\s*(?:[（(][^()（）\n]{0,50}[)）])?\s*[:：]?\s*([A-Z][0-9][A-Z0-9]{6,13})\b',re.I)
PAINT=re.compile(r'((?:PN[A-Z0-9]{7}|TSB[A-Z0-9]{6}))(?![A-Z0-9])',re.I)
PRIMER=re.compile(r'(?<!背)(?:正面底漆|正底漆|面底漆|面底|正底|(?<![背面])底漆)\s*[:：]?\s*([A-Z]{2,5}[A-Z0-9]{4,9}|\d[A-Z0-9]{3})\b',re.I)
CONT=re.compile(r'承上(?:一)?頁|承上[一前]班|接續上[一前]班|承接上[一前]班|續上(?:一)?頁|承前(?:一)?頁')
APPROVAL=re.compile(r'(?:客戶|營業|烤品|品保|工程師|課長|技術部|蘇工|簡工|陳課|吳工).{0,55}(?:同意|允許|指示|確認).{0,15}(?:投產|生產)|同意(?:可|直接|先行|先)?(?:投產|生產)|暫留待判',re.I)
DEVIATION=re.compile(r'不符|不足|過高|過低|超過|超規|異常|不佳|髮絲|污染|NG|偏高|偏低|疑慮',re.I)
REASONS={'膜厚異常':r'膜厚.{0,10}(?:不足|過低|過高|超過|超標|不符|偏低|偏高)|(?:不足|過低|過高).{0,4}膜厚','色差異常':r'色差.{0,12}(?:過大|不符|超規|異常|NG)|偏色','光澤異常':r'光澤.{0,10}(?:不足|過高|過低|超過|不符|異常|NG)','黏度異常':r'黏度.{0,8}(?:過高|過低|異常|不足)|流動性不佳','表面品質異常':r'表面.{0,10}(?:不佳|不良|NG|異常)|髮絲|顆粒|氣泡|火山孔|游痕|龜裂|輥痕|壓痕|塗抹不均|塗膜不均','物性異常':r'MEK.{0,18}(?:NG|見底漆|脫漆)|鉛筆硬度.{0,15}NG|物性.{0,5}NG','塗料異常':r'油漆異常|塗料異常|不相容','設備/製程異常':r'輥輪.{0,8}(?:異常|損傷)|電腦色差板異常|漆盤.{0,12}溢出|設備異常'}

def norm(x):
    return '' if pd.isna(x) else unicodedata.normalize('NFKC',str(x)).replace('\x7f','').replace('\x00','').strip()

def number(x):
    return CN.get(x, int(x) if x and x.isdigit() else 0)

def minutes(x):
    v=pd.to_numeric(x,errors='coerce'); return float(v) if pd.notna(v) and np.isfinite(v) and v>=0 else np.nan

def clock(x):
    if isinstance(x,(dt.time,dt.datetime)): return x.hour*60+x.minute
    if isinstance(x,(float,np.floating)) and 0<=x<1: return round(x*1440)
    s=norm(x); m=re.fullmatch(r'(\d{1,2}):(\d{2})(?::\d{2})?',s)
    if m: h,mi=map(int,m.groups())
    else:
        s=re.sub(r'\.0$','',s)
        if not re.fullmatch(r'\d{1,4}',s): return None
        h,mi=divmod(int(s),100)
    return h*60+mi if 0<=h<24 and 0<=mi<60 else None

def parse_date(x):
    if isinstance(x,(int,float,np.integer,np.floating)) and pd.notna(x) and 20000<x<80000: return pd.to_datetime(x,unit='D',origin='1899-12-30').normalize()
    v=pd.to_datetime(x,errors='coerce'); return v.normalize() if pd.notna(v) else pd.NaT

def pass_info(t):
    # Only the trial header indicates the current PASS; references in body are not current PASS.
    h=re.search(r'試塗\s*(?:訂單)?\s*\(([^)]{1,100})\)',t,re.I)
    header=h.group(1) if h else ''
    converted=bool(re.search(r'(?:改為|改成|改回|修改為)\s*(?:1\s*/\s*1\s*PASS|單\s*PASS|1\s*PASS)',t,re.I))
    frac=re.search(r'(\d+)\s*/\s*(\d+)\s*PASS',header,re.I)
    m=re.search(r'第\s*('+NUM+r')\s*PASS',header,re.I)
    if converted: return '',True,'PASS方式變更，需確認實際工序'
    if frac:
        p,total=map(int,frac.groups()); return (str(p) if total>1 else ''),total>1,'' if total>1 else '明示單PASS'
    if m: return str(number(m.group(1))),True,''
    if re.search(r'[2-9]\s*PASS|多\s*PASS',header,re.I): return '',True,'PASS序號未明'
    return '',False,''

# Measurement tokens are never paint identifiers, including normalized micro signs.
MEASUREMENT_TOKEN=re.compile(r'\d+(?:\.\d+)?\s*(?:UM|[Μµμ]M|MM|CM|GU|NM|M)(?![A-Z0-9])',re.I)

def valid_material_code(value):
    code=norm(value).upper()
    return bool(code and not MEASUREMENT_TOKEN.fullmatch(code) and not re.fullmatch(r'\d+(?:\.\d+)?',code))

# R14: explicit coating designation wins; a bare main trial paint is top coat.
MATERIAL_LABEL=re.compile(r'(背面底漆|背底漆|背底|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面)\s*[:：]?\s*(?:[A-Z]?\d{2})?$',re.I)
LABELLED_FULL=re.compile(r'(?:背面底漆|背底漆|背底|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面)\s*[:：]?\s*((?:PS[A-Z0-9]{7}|PN[A-Z0-9]{7}|TSB[A-Z0-9]{6}))(?![A-Z0-9])',re.I)

def material_mentions(t):
    spans={(m.start(1),m.end(1)):m.group(1).upper() for m in PAINT.finditer(t)}
    spans.update({(m.start(1),m.end(1)):m.group(1).upper() for m in LABELLED_FULL.finditer(t)})
    raw=[]
    for (start,end),code in sorted(spans.items()):
        if not valid_material_code(code): continue
        lab=MATERIAL_LABEL.search(t[max(0,start-28):start])
        raw.append((start,end,code,layer_name(lab.group(1)) if lab else None))
    explicit={}
    for _,_,code,lay in raw:
        if lay: explicit.setdefault(code,set()).add(lay)
    out=[]; seen={}
    for i,(start,end,code,lay) in enumerate(raw):
        if lay is None:
            if len(explicit.get(code,set()))==1: lay=next(iter(explicit[code]))
            elif code in seen: lay=seen[code]
            # A known primer family with direct primer-quality evidence is not an unspecified top coat.
            elif code.startswith('PNBP') and re.search(r'正底漆(?:總)?膜厚|正底漆表面|面底漆表面|面底漆(?:總)?膜厚',t): lay='底漆'
            elif i==0: lay='面漆'
            elif code.startswith('PNBP'): lay='底漆'
        if lay: seen[code]=lay
        out.append((start,end,code,lay))
    return out

def paint_codes(t):
    mentions=material_mentions(t)
    primers=[code for _,_,code,lay in mentions if lay=='底漆']
    tops=list(dict.fromkeys(code for _,_,code,lay in mentions if lay=='面漆'))
    if not primers:
        p=next((m for m in PRIMER.finditer(t) if valid_material_code(m.group(1))),None)
        if p: primers.append(p.group(1).upper())
    return (primers[0] if primers else ''),' / '.join(tops)

# R15: a dated prior trial/return is background, not a new defect or current return.
# Require an explicit historical date or prior-trial wording AND past return/closure.
HISTORICAL_TRIAL=re.compile(r'(?:\d{1,2}\s*[/月]\s*\d{1,2}\s*日?\s*|(?:前次|上次|先前|之前)\s*)試塗[^,，。;；\n()（）]{0,100}?(?:退料|退漆|暫緩投產)(?=\s*(?:[,，。;；\n()（）/]|$))',re.I)

def current_trial_text(t):
    return HISTORICAL_TRIAL.sub('',t)

# A length-qualified trial is an actual observation, not a PASS or a numbered instruction.
TRIAL_LENGTH=re.compile(r'\s*試(?:塗|製)\s*(?:約\s*)?\d+(?:\.\d+)?\s*(?:公尺|米|M(?![A-Z]))',re.I)
RESULT_PREFIX=re.compile(r'\s*(?:試塗(?:最終)?結果|試塗\s*[:(\[]|[:(\[]|(?:NG|OK)(?![A-Z]))',re.I)
RESULT_TOKEN=re.compile(r'\s*(?:試塗(?:最終)?結果\s*)?[:(\[ /]*\s*(?:試塗(?:最終)?結果\s*[: /]*)?\s*(OK|NG)(?![A-Z])',re.I)

def markers(t):
    out=[]; matches=list(ORD.finditer(t))
    for i,m in enumerate(matches):
        n=number(m.group(1) or m.group(2))
        tail=t[m.end():matches[i+1].start() if i+1<len(matches) else len(t)]
        length=TRIAL_LENGTH.match(tail)
        if not (length or RESULT_PREFIX.match(tail)): continue
        # Do not read a prospective or production instruction as an observed trial.
        if re.search(r'(?:準備|預計|預定|安排|待|將|擬|再進行)\s*$',t[max(0,m.start()-12):m.start()]): continue
        if length:
            # E.g. 第二次試塗20米\n(試塗結果OK), or 第三次試塗50米,並將...\n(試塗結果OK).
            # Only look at the immediate clause or following result line, never later trials.
            remainder=tail[length.end():]
            head=re.split(r'\n',remainder,1)[0][:160]
            next_line=re.match(r'[^\n]{0,180}\n\s*(?=\(?\s*試塗結果)',remainder)
            status=RESULT_TOKEN.match(head) or (RESULT_TOKEN.match(remainder[next_line.end():]) if next_line else None)
        else:
            head=re.split(r'[\n\r]',tail,1)[0][:160]
            status=RESULT_TOKEN.match(head)
        result=status.group(1).upper() if status else ''
        if not result:
            par=re.match(r'\s*\(([^)]{1,65})\)',head)
            if par and not re.search(r'再試|若NG|若OK',par.group(1),re.I):
                statuses=re.findall(r'(?<![A-Z])(OK|NG)(?![A-Z])',par.group(1),re.I)
                if len(set(x.upper() for x in statuses))==1: result=statuses[0].upper()
        if not result and re.search(r'膜厚(?:過高|過低|不足)|色差(?:過大|超規)|表面(?:樣態|品質)(?:不佳|NG)',head,re.I) and RETRY.search(head): result='NG'
        out.append((n,result,m.start()))
    if len(out)>=3:
        first=out[0]; later=out[1:]
        # 第六次試塗結果:OK in a header is not a sixth measurement before 試1..試4.
        head=t[first[2]:later[0][2]]
        if re.match(r'第\s*(?:'+NUM+r')\s*次\s*試塗結果',head,re.I) and len({n for n,_,_ in later})>=2 and first[0]>later[0][0] and not measured(head):
            out=later
    return out

def generic_result(t):
    ms=list(re.finditer(r'(?:最終試塗結果|試塗最終結果|試塗結果)\s*[:：/ ]*\s*(OK|NG)(?![A-Z])',t,re.I))
    final=''; plain=''
    for m in ms:
        prefix=t[max(0,m.start()-12):m.start()]
        if re.search(r'(?:第\s*(?:'+NUM+r')\s*次|試(?:塗)?\s*\d+)\s*[:( ]*$',prefix): continue
        # A length-qualified ordinal's own result is not an event-level summary.
        prior=[o for o in ORD.finditer(t,0,m.start())]
        if prior:
            between=t[prior[-1].end():m.start()]; length=TRIAL_LENGTH.match(between)
            if length and len(between)<=200 and between.count('\n')<=1 and not re.search(r'膜厚\s*[:=]?\s*\d|(?<![A-Z])E\s*[:=]',between,re.I): continue
        if '最終' in m.group(0): final=m.group(1).upper()
        else: plain=m.group(1).upper()
    return final,plain


def single_measurement_set(t):
    """One measurement set, including explicitly documented front/back measurements."""
    if not re.search(r'(?:色差\s*)?E\s*[:=]|膜厚\s*[:]?\s*\d|光澤\s*[:]?\s*\d',t,re.I): return False
    t=re.sub(r'(?:上限|下限|規範|標準)\s*E\s*[:=]\s*\d+(?:\.\d+)?', '',t,flags=re.I)
    e_count=len(re.findall(r'(?<![A-Z])E\s*[:=]',t,re.I))
    if e_count<=1: return True
    if e_count!=2: return False
    front=bool(re.search(r'正面(?:漆)?(?:總)?膜厚|正面\s*(?:色差\s*)?E\s*[:=]|正面\s*\n',t,re.I))
    back=bool(re.search(r'背(?:面|底漆)(?:總)?膜厚|背面\s*(?:色差\s*)?E\s*[:=]|背面\s*\n',t,re.I))
    return front and back

# Production decisions are distinct from quality results. Do not treat earlier trial NG
# as a final rejection; only use explicit closure or a final production decision.
PRODUCTION_ORD=re.compile(rf'(?:以|依|採用)\s*第\s*({NUM})\s*次\s*(?:試塗)?\s*(?:之|的)?條件\s*(?:正式|正常)?(?:投產|生產)',re.I)
PRODUCTION_OK=re.compile(r'確認後(?:可|即|正常)?(?:投產|生產)|(?:指示|決定|通知)(?:以[^\n。；]{0,30}條件)?\s*(?:正常|正式|直接|繼續)?(?:投產|生產)|(?:試塗|試製)(?:合格|OK)[，,。； ]*(?:可|開始|正式)?(?:投產|生產)',re.I)
RETURN=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日|結束|換色)|(?:決定|指示|通知|辦理|直接|油漆|塗料)(?:暫時)?退料|退料(?:不|暫不)投產|NG[，,/ ]*退料|留板退料',re.I)
NO_PRODUCTION=re.compile(r'暫緩投產|暫不投產|不予投產|不投產|停止試塗|取消生產|不再試塗|試塗失敗',re.I)
SPECIAL_PRODUCTION=re.compile(r'(?:客戶|業主|客方|客人)[^\n。；]{0,35}(?:同意|允許|接受)[^\n。；]{0,16}(?:投產|生產)|特採|特別放行',re.I)


def outcome(ts, lasttext, obs, explicit, plain, hard_closed, pending):
    """Return final result, production disposition, evidence, selected trial and closure.
    Unknown observations remain unknown. An all-NG inference requires a closed event.
    """
    # Ignore prior-return dates in trial headers (e.g. PVF/6月24日NG退).
    current=re.sub(r'試塗\s*\([^)]*\)', '', current_trial_text(lasttext), flags=re.I)
    nmax=max(obs,default=0)
    picked=list(PRODUCTION_ORD.finditer(ts)); chosen=number(picked[-1].group(1)) if picked else 0
    # Generic result is an event summary; explicit final takes precedence.
    summary=explicit or plain
    production=bool(picked or PRODUCTION_OK.search(current))
    special=bool(SPECIAL_PRODUCTION.search(current))
    # Do not interpret '不退料/無需退料' or a conditional return as an actual return.
    return_text=re.sub(r'(?:不需|無需|不用|不|未|若|如需|必要時)(?:暫時)?退料', '', current)
    returned=bool(RETURN.search(return_text)); stopped=bool(NO_PRODUCTION.search(current))
    last=obs.get(nmax,{}).get('res','')
    all_ng=bool(nmax and all(obs.get(i,{}).get('res')=='NG' for i in range(1,nmax+1)))
    # Explicit contrary decisions require review, not silent promotion to OK.
    if (returned or stopped) and (summary=='OK' or production or special):
        return '',UNKNOWN,'生產/退料或最終結果矛盾，需核對',0,False
    if summary=='NG' and (production or special or last=='OK'):
        return '',UNKNOWN,'最終NG與生產指示/末次OK矛盾，需核對',0,False
    if returned: return 'NG','退料','備註明示退料',0,True
    if special: return '特採','特採投產','客戶同意或特採放行',chosen,True
    if summary=='OK': return 'OK','可投產','試塗結果明示OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if production: return 'OK','可投產','依生產指示推定OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if all_ng and not pending and (hard_closed or stopped or summary=='NG'):
        return 'NG','推定退料','各次皆NG且試塗已結束；依現場規則推定退料',0,True
    if summary=='NG' and not pending: return 'NG','不投產','試塗結果明示NG；退料未明示',0,True
    if stopped: return 'NG','不投產','備註明示停止或不投產',0,True
    if last=='OK' and not pending: return 'OK','可投產','末次試塗明示OK',nmax,True
    return '',UNKNOWN,'尚無足夠結束/投產證據',0,False

BATCH=re.compile(r'(?<![A-Z0-9])(?:N\d{3}[-－][A-Z0-9]{2,8}|[A-Z]\d{8,12})(?![A-Z0-9])',re.I)
STOP=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日)|暫緩投產|暫不投產|退料換色|退料結束|試塗結束|PVF製程結束|正式生產')
CHANGE=re.compile(r'換[一二三四五六七八九十\d]*料|換色|更換顏色|清洗漆盤|製程結束')
RETRY=re.compile(r'再試(?:塗|一次)|再試一次|重新試塗|再取板|重試')
BUCKETS=['1次','2次','3次','≥4次']

# Infer a single additional retry only when the latest numbered trial is NG,
# the same record describes a retry, and the current event has a final OK.
# An inferred count is not an independently measured trial result.
def infer_retry_count(lasttext, obs, final, terminal, chosen, flags):
    nmax=max(obs,default=0)
    if not nmax or not terminal or final!='OK' or obs[nmax].get('res')!='NG': return None
    if chosen or any('衝突' in f or '矛盾' in f for f in flags): return None
    last_marks=markers(lasttext)
    if not last_marks or last_marks[-1][0]!=nmax or last_marks[-1][1]!='NG': return None
    explicit,plain=generic_result(lasttext)
    if (explicit or plain)!='OK': return None
    tail=lasttext[last_marks[-1][2]:]
    # Do not interpret a planned/conditional trial, or an explicitly multiple retry, as one completed retry.
    if re.search(r'多次|數次|反覆|再試\s*(?:[2-9]|[二兩三四五六七八九十])\s*次|(?:預計|預定|擬|若|必要時|待[^，,。；\n]{0,35}後)\s*[^，,。；\n]{0,12}(?:再試|重試)',tail,re.I): return None
    retries=list(re.finditer(r'再試(?:塗(?:一次)?|一次)|重新試塗|重試一次',tail,re.I))
    if len(retries)!=1: return None
    return nmax+1



def batch_ids(t):
    # Only batch-like tokens in a labelled batch context (or standalone N-series batch).
    out=[]
    for m in BATCH.finditer(t):
        before=t[max(0,m.start()-36):m.start()]
        if m.group().upper().startswith('N') or re.search(r'批號|BATCH',before,re.I):
            out.append(m.group().upper().replace('－','-'))
    return list(dict.fromkeys(out))

def batch_pairs(t):
    # Pair with nearest preceding paint code, never broadcast backside batches to front paint.
    codes=list(PAINT.finditer(t)); out=[]
    for m in BATCH.finditer(t):
        b=m.group().upper().replace('－','-')
        if b not in batch_ids(t): continue
        prev=[c for c in codes if c.end()<=m.start() and m.start()-c.end()<95]
        if prev: out.append((b,prev[-1].group().upper()))
    return out

def route_mode(t,multi):
    if re.search(r'(?:改為|改成|改回|修改為)\s*(?:1\s*/\s*1\s*PASS|單\s*PASS|1\s*PASS)',t,re.I): return '單PASS','是'
    if re.search(r'單\s*PASS|1\s*/\s*1\s*PASS',t,re.I):
        return ('多/單PASS混合','是') if multi else ('單PASS','否')
    return ('多PASS' if multi else '一般'),'否'

def pvf_current_keyword(t):
    # Historical sample comparisons and future/next PVF process references
    # alone do not establish that the current trial is PVF.
    if re.search(r'試塗\s*(?:訂單)?\s*\([^)]*PVF|PVF\s*(?:試塗|試製)',t,re.I): return True
    cleaned=re.sub(r'(?:排程變更|改為|轉為|接續|接著|後續|下一單|下一訂單)\s*PVF\s*(?:製程|生產|訂單)?','',t,flags=re.I)
    cleaned=re.sub(r'PVF\s*(?:[\u4e00-\u9fff]{0,8}色(?:系)?(?:保留)?板|保留板|標準板|樣板|色板|製程結束|結束)', '',cleaned,flags=re.I)
    return bool(re.search(r'PVF',cleaned,re.I))

def scope(t):
    if re.search(r'試塗\s*\(\s*TEXTURE',t,re.I): return False
    return bool(re.search(r'PVF|PNB',t,re.I) and re.search(r'試塗|試覆塗',t))

# V30: count measured attempts independently of closing disposition.
HANDOVER_ONLY=re.compile(r'交接[^。；\n]{0,18}(?:試覆塗|試塗)|交班[^。；\n]{0,18}試塗|待下股試塗')
END_SWITCH=re.compile(r'換色生產後續訂單|換色生產下一(?:筆|個)?訂單')
FOLLOWUP=re.compile(r'後續試塗|再試(?:塗|一次)|再試塗確認')
def measured(t):
    return bool(re.search(r'(?<![A-Z])E\s*[:=]|(?:總)?膜厚\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:um|/)|光澤\s*[:=]?\s*\d',t,re.I))
def pure_handover(t):
    return bool(HANDOVER_ONLY.search(t) and not measured(t) and not any(generic_result(t)) and not markers(t))
def actual_attempts(event):
    """Row-level evidence map; explicit ordinal wins, front/back and N/S are one row-level attempt."""
    obs=event['obs']; mapping={}; synthetic=[]; last=0
    for r in event['rows']:
        t=r[REMARK]; marks=markers(t); f,g=generic_result(t)
        if r.get('_handover') or pure_handover(t): continue
        if marks:
            last=max(last,max(n for n,_,_ in marks)); continue
        if measured(t) and (g or f) and single_measurement_set(t):
            n=last+1
            # An unnumbered result before a later explicit ordinal is only assignable if the ordinal leaves space.
            if n in obs: continue
            mapping[r['原始列號']]=n; synthetic.append(n); obs[n]={'res':g or f,'text':[f"Excel列{r['原始列號']}："+t],'inferred':True}; last=n
    return mapping,synthetic

def parse_source(df, source_sheet='Sheet1', selected_pvf=False):
    df=df.copy(); df.columns=[norm(c) for c in df.columns]
    missing=[x for x in REQUIRED if x not in df];
    if missing: raise ValueError('缺少欄位：'+', '.join(missing))
    df.insert(0,'原始列號',np.arange(len(df))+2); total=len(df)
    df=df[df['線別'].map(norm).str.upper().eq('43CP')].copy(); line_count=len(df)
    df[DATE]=df[DATE].map(parse_date); df[REMARK]=df[REMARK].map(norm); df[MIN]=df[MIN].map(minutes)
    for c in ['開始時間','結束時間','Source_File','停機代號','停機代號說明']:
        if c not in df: df[c]=''
    df['_clock']=df['開始時間'].map(clock); df['_end']=df['結束時間'].map(clock)
    dupcols=['線別',DATE,'開始時間','結束時間',MIN,'停機代號',REMARK]
    dup=df.duplicated(dupcols,keep='first'); duplicates=df.loc[dup,'原始列號'].tolist(); df=df.loc[~dup].copy()
    df=df.sort_values([DATE,'_clock','原始列號'],na_position='last',kind='stable')
    # Pass 1: build a global batch/code index before filtering remarks.
    batch_index={}; batch_evidence={}; records=df.to_dict('records')
    for r in records:
        t=r[REMARK]
        primer,top=paint_codes(t); front=set(top.split(' / '))|{primer}
        for batch,code in batch_pairs(t):
            batch_index.setdefault(batch,set()).add(code)
            if code.startswith('PNB') or (code in front and re.search(r'試塗\s*(?:訂單)?\s*\([^)]*PVF|PVF\s*試塗',t,re.I) and not re.search(r'PVF(?:結束|製程結束)|試塗\s*\(TEXTURE',t,re.I)):
                batch_evidence.setdefault((batch,code),[]).append(r['原始列號'])
    batch_map={b:next(iter(c)) for b,c in batch_index.items() if len(c)==1 and (b,next(iter(c))) in batch_evidence}
    events=[]; rows=[]; active=None; candidates=[]; identified={'PVF關鍵字':0,'PNB塗料代碼':0,'塗料批號比對':0,'關聯紀錄':0}
    for r in records:
        t=r[REMARK]; order_match=ORDER.search(t) or re.search(r'首投\s*\(PVF\)\s*[:：]\s*([A-Z][0-9][A-Z0-9]{6,13})\b',t,re.I); order=order_match.group(1).upper() if order_match else ''
        cont=bool(CONT.search(t)); mark=markers(t); p,top=paint_codes(t); batches=batch_ids(t)
        codes={m.group(1).upper() for m in PAINT.finditer(t)}
        paired=batch_pairs(t); front_batches={b for b,c in paired if c in set(top.split(' / ')) or c==p}
        if not front_batches and not paired: front_batches=set(batches)
        evidence=[]; refs=[]
        # Exclude explicit different coating jobs or PVF only mentioned as next/previous process.
        other=bool(re.search(r'試塗\s*(?:訂單)?\s*\([^)]*(?:TEXTURE|輝彩|SMP|PE製程)[^)]*\)',t,re.I) or re.search(r'PVF(?:結束|製程結束)|後續.{0,12}(?:接續|接著)試塗PVF',t,re.I))
        if pvf_current_keyword(t) and not other: evidence.append('PVF關鍵字')
        if not other and any(c.startswith('PNB') for c in codes): evidence.append('PNB塗料代碼')
        inferred={batch_map[b] for b in front_batches if b in batch_map}
        if inferred and (not codes or bool(codes & inferred)) and not other:
            evidence.append('塗料批號比對')
            refs=[str(i) for b in front_batches if b in batch_map for i in batch_evidence.get((b,batch_map[b]),[])][:30]
            if not top and not p and len(inferred)==1:
                c=next(iter(inferred)); p=c if c.startswith('PNBP') else ''; top='' if p else c
        for item in evidence: identified[item]+=1
        pno,multi,pnote=pass_info(t); actual,changed=route_mode(t,multi); fr,plain=generic_result(t)
        trial_kind=bool(re.search(r'產品試製|試塗',norm(r['停機代號說明'])))
        trial_text=bool(re.search(r'試塗|試覆塗',t))
        # A user-selected PVF worksheet supplies resin scope, not proof of a trial.
        # Never silently override explicit contradictory resin information.
        if selected_pvf and not other and not evidence and (trial_text or trial_kind or cont):
            evidence.append('指定PVF工作表')
            identified.setdefault('指定PVF工作表',0); identified['指定PVF工作表']+=1
        # A quality inspection/recap is not another physical trial. Keep source row in audit.
        if not trial_kind and re.search(r'品質異常之缺陷確認|品質檢驗停機看板',norm(r['停機代號說明'])):
            if evidence:
                candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'品質檢驗／試塗摘要，非新增試塗；保留供核對'})
            continue
        is_scope=bool(evidence and not other and (trial_text or (trial_kind and (mark or fr or plain))))
        gap=None
        if active and pd.notna(r[DATE]) and pd.notna(active['last_date']) and pd.notna(r['_clock']) and pd.notna(active['last_clock']):
            gap=(r[DATE]-active['last_date']).days*1440+float(r['_clock'])-float(active['last_clock'])
        ns=[n for n,_,_ in mark]; lastmax=max(active['obs'],default=0) if active else 0
        same_paint=bool(active and top and active['top'] and top==active['top'])
        same_batch=bool(active and front_batches and active['batches'] and front_batches==active.get('last_batches',active['batches']))
        same_order=bool(active and order and order==active['order'])
        compatible=bool(active and (not order or not active['order'] or same_order) and (not pno or not active['pass'] or pno==active['pass']) and (not top or not active['top'] or same_paint) and (not front_batches or not active['batches'] or same_batch))
        sequential=bool(ns and min(ns)>1 and min(ns)==lastmax+1 and (same_paint or same_batch or same_order or (cont and compatible and gap is not None and 0<=gap<=180)))
        handover=bool(trial_kind and (pure_handover(t) or (cont and re.search(r'交接|交班',t) and not ns and not fr and not plain)))
        # Different activity or a clear material change terminates the link, not the next row's trial.
        if active and not trial_kind and CHANGE.search(norm(r['停機代號說明'])) and not cont: active=None; compatible=False
        observed=bool(mark or fr or plain or handover)
        link=bool(active and compatible and gap is not None and 0<=gap<=180 and trial_kind and observed and not other and not active['hard_closed'] and not (1 in ns) and (sequential or (cont and (not ns or min(ns)>lastmax or (min(ns)==lastmax and same_batch)))) and (not active['closed'] or sequential or (cont and (same_batch or same_paint or same_order))))
        # R18: PASS is a process step, not a new trial episode when the sequence continues.
        # Both order and front paint must match. Require a close, same-day actual trial,
        # plus an explicit next ordinal or a documented planned change to this PASS.
        cross_pass_inferred=False
        if (not link and active and trial_kind and not other and same_order and same_paint
                and pno and active.get('last_pass',active['pass']) and pno!=active.get('last_pass',active['pass'])
                and r[DATE]==active['last_date'] and not active['hard_closed']
                and (not front_batches or not active['batches'] or same_batch)
                and measured(t) and active['rows'] and lastmax>=1):
            prev=active['rows'][-1]; prev_end=prev['_end']
            prev_t=prev[REMARK]
            target=re.search(r'後續試塗[^。；\n]{0,35}第\s*('+NUM+r')\s*PASS',prev_t,re.I)
            planned=bool(target and str(number(target.group(1)))==pno)
            adjacent=bool(pd.notna(prev_end) and pd.notna(r['_clock']) and 0<=r['_clock']-prev_end<=180)
            not_released=not bool(SPECIAL_PRODUCTION.search(prev_t) and not FOLLOWUP.search(prev_t))
            if adjacent and not_released and ((ns and min(ns)==lastmax+1) or (not ns and planned and (plain or fr) and single_measurement_set(t))):
                if not ns:
                    mark=[(lastmax+1,plain or fr,0)]; ns=[lastmax+1]; cross_pass_inferred=True
                link=True
                active['flags'].add('R18同訂單同面漆跨PASS連續試塗，依實際序次合併')
        # R16: explicit continuation can change paint batch within a trial episode.
        # Require the same paint, sequential actual ordinal, same date/PASS/order scope,
        # an immediately preceding retry instruction, and no intervening change/closure.
        batch_change_link=False
        if (not link and active and trial_kind and not other and cont and same_paint
                and front_batches and active['batches'] and not same_batch
                and (not order or not active['order'] or same_order)
                and (not pno or not active['pass'] or pno==active['pass'])
                and r[DATE]==active['last_date'] and gap is not None and 0<=gap<=180
                and ns and min(ns)==lastmax+1 and lastmax>=1
                and not active['hard_closed'] and not active['closed']
                and RETRY.search(active['rows'][-1][REMARK])):
            link=True; batch_change_link=True
            active['flags'].add('R16承上頁連續試塗，批號變更：'+ ' / '.join(sorted(active['batches']))+' → '+' / '.join(sorted(front_batches)))
        # R18: continuation after inspection/equipment work, where the source still explicitly says 承上頁.
        # Same paint and compatible order/PASS/batch are all required; a batch match alone is never sufficient.
        if not link and trial_kind and not other and cont and top and mark and measured(t):
            prior=events[-1] if events else None
            if prior and prior['top']==top and prior['last_date']==r[DATE] and (not order or order==prior['order']) and (not pno or not prior['pass'] or pno==prior['pass']) and front_batches and front_batches==prior.get('last_batches',prior['batches']) and not prior['hard_closed']:
                prev_end=prior['rows'][-1]['_end']; prev_ord=max(prior['obs'],default=0)
                if pd.notna(prev_end) and pd.notna(r['_clock']) and 0<=r['_clock']-prev_end<=180 and prev_ord and prev_ord+1 in ns:
                    # A single measurement with conflicting summary/body ordinal is one attempt, not two.
                    if len(set(ns))>1 and single_measurement_set(t) and set(ns)=={prev_ord,prev_ord+1}:
                        mark=[m for m in mark if m[0]==prev_ord+1]; ns=[m[0] for m in mark]
                        prior['flags'].add('R18同筆試塗標題與內文序次不同；單組量測依連續次序計一次，請核對')
                    if min(ns)==prev_ord+1:
                        active=prior; link=True; active['flags'].add('R18同塗料同批號承上頁，依前次結束時間連結')
        # A pure handover links only to the immediate compatible actual trial (same date/material, <=180 min).
        if not link and active and compatible and gap is not None and 0<=gap<=180 and trial_kind and observed and not other and active['rows'] and pure_handover(active['rows'][-1][REMARK]):
            link=True
        # Explicit planned follow-up of the same PASS may span an intervening other PASS.
        # Require same date/order/paint, unnumbered independent measurements, and no intervening same-PASS event.
        if not link and trial_kind and not other and order and pno and not ns and plain and measured(t):
            previous=next((v for v in reversed(events) if v['order']==order and v['pass']==pno),None)
            if previous and previous['last_date']==r[DATE] and previous['top']==top and not previous['hard_closed'] and not previous['obs'] and previous['plain']=='OK' and FOLLOWUP.search(previous['rows'][-1][REMARK]) and measured(previous['rows'][-1][REMARK]) and (not front_batches or not previous['batches'] or front_batches==previous['batches']):
                between=events[events.index(previous)+1:]
                if between and all(v['order']==order and v['pass'] and v['pass']!=pno for v in between):
                    active=previous; link=True
        if link and not evidence: evidence.append('關聯紀錄'); identified['關聯紀錄']+=1
        if not link and not is_scope:
            if evidence and not other and (trial_text or trial_kind): candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'非試塗或關聯待確認'})
            continue
        # A continuation with no observed result cannot become a new trial solely by its keyword.
        if not link and (cont or not trial_kind and same_order) and not observed:
            candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'承接來源待確認'}); continue
        if not link:
            active={'id':f'E{r["原始列號"]:06d}','date':r[DATE],'order':order,'pass':pno,'multi':multi,'primer':p,'top':top,'batches':set(front_batches),'evidence':set(evidence),'actual':actual,'changed':changed,'rows':[],'obs':{},'final':'','plain':'','flags':set(),'closed':False,'hard_closed':False,'last_date':r[DATE],'last_clock':r['_clock']}
            events.append(active)
            if cont: active['flags'].add('承接來源待確認')
            if selected_pvf and evidence==['指定PVF工作表']: active['flags'].add('PVF依指定工作表，請核對')
            if ns and min(ns)>1: active['flags'].add('起始試塗次序待確認')
        else: active['flags'].add('自動合併，請核對')
        if handover: active['flags'].add('交接時間已另列，不計入試塗停機')
        if pnote and pnote!='明示單PASS': active['flags'].add(pnote)
        if not active['order'] and order: active['order']=order
        if not active['pass'] and pno: active['pass']=pno
        if pno:
            active.setdefault('passes',set()).add(pno); active['last_pass']=pno
        active['multi']|=multi; active['batches'].update(front_batches); active['evidence'].update(evidence)
        if front_batches: active['last_batches']=set(front_batches)
        if changed=='是': active['changed']='是'; active['actual']=actual
        if re.search(r'改回第一PASS|試塗2PASS的第一PASS',t,re.I) and active['actual']=='單PASS': active['actual']='多/單PASS混合'; active['changed']='是'; active['multi']=True
        if not active['primer']: active['primer']=p
        elif p and p!=active['primer']: active['flags'].add('底漆代碼不一致')
        if not active['top']: active['top']=top
        active['rows'].append({**r,'_handover':handover}); active['last_date']=r[DATE]; active['last_clock']=r['_clock']
        for n,res,pos in mark:
            old=active['obs'].get(n,{'res':'','text':[]})
            if old['res'] and res and old['res']!=res: active['flags'].add(f'第{n}次結果衝突'); old['res']=''
            elif res: old['res']=res
            heading=t[pos:].split('\n',1)[0]
            if res=='NG' and not re.search(r'(?<![A-Z])NG(?![A-Z])',heading,re.I) and RETRY.search(heading): old['inferred']=True
            if cross_pass_inferred: old['inferred']=True
            old['text'].append(f"Excel列{r['原始列號']}："+t[pos:pos+180]); active['obs'][n]=old
        if fr: active['final']=fr
        if plain: active['plain']=plain
        current_t=current_trial_text(t); active['hard_closed']=bool(STOP.search(current_t) or RETURN.search(current_t) or NO_PRODUCTION.search(current_t) or END_SWITCH.search(current_t)); active['closed']=bool(active['hard_closed'] or (mark and mark[-1][1]=='OK'))
        rows.append({'事件編號':active['id'],'原始列號':r['原始列號'],'工作表':source_sheet,'Source_File':r.get('Source_File',''),DATE:r[DATE],'開始時間':norm(r['開始時間']),'結束時間':norm(r['結束時間']),MIN:r[MIN],'計入試塗停機':not handover,'停機代號說明':r['停機代號說明'],REMARK:t,'PVF判定依據':' / '.join(evidence),'批號比對來源列號':', '.join(refs),'連結方式':('R16承上頁連續試塗（批號變更）' if batch_change_link else '試塗交接' if handover else '次序/批號/代碼及時間相符' if link else '新事件候選')})
    # Order-level classification before analysis filters; ambiguous route changes marked, not guessed.
    multi_orders={e['order'] for e in events if e['order'] and e['multi']}
    result=[]; detail=[]
    for e in events:
        ts='\n\n'.join(r[REMARK] for r in e['rows']); obs=e['obs']; flags=e['flags']; nmax=max(obs,default=0)
        order_type=MULTI if e['multi'] or (e['order'] and e['order'] in multi_orders) else NORMAL
        if not e['order']: flags.add('訂單號碼未確認')
        if order_type==MULTI and not e['pass'] and e['actual']!='單PASS': flags.add('PASS序號未確認')
        if not e['top']: flags.add('面漆代碼未確認')
        reviewed_r13=any('R13人工審議' in f for f in flags)
        if reviewed_r13:
            # The header also contains a specification E:2.5, not a separate trial.
            rr=e['rows'][-1]; obs[2]={'res':'NG','text':[f"Excel列{rr['原始列號']}："+rr[REMARK]],'inferred':True}; nmax=2
        lasttext=e['rows'][-1][REMARK]; first=obs.get(1,{}).get('res','')
        n=np.nan; lower=float(nmax) if nmax else np.nan; suggested=np.nan; method='待確認'; basis='無完整次數紀錄'; inferred_first=''
        last_marks=markers(lasttext)
        last_segment=lasttext[last_marks[-1][2]:] if last_marks else lasttext
        pending=bool((RETRY.search(last_segment) or re.search(r'再試|重試',last_segment)) and not (nmax and obs.get(nmax,{}).get('res')=='OK'))
        final,production,final_basis,chosen,terminal=outcome(ts,lasttext,obs,e['final'],e['plain'],e['hard_closed'],pending)
        if '矛盾' in final_basis: flags.add(final_basis)
        if not final: flags.add('最終結果待確認')
        if '推定' in final_basis: flags.add('最終結果/生產判定含推定，請核對')
        if chosen and chosen in obs and final=='OK':
            if obs[chosen]['res']=='NG': flags.add('採用條件與明示NG矛盾'); final= ''; production=UNKNOWN; final_basis+='；採用條件與明示NG矛盾'; terminal=False
            elif not obs[chosen]['res']: obs[chosen]['res']='OK'; obs[chosen]['inferred']=True
        if chosen and chosen not in obs: flags.add('採用次序無實測紀錄，請核對')
        first=obs.get(1,{}).get('res','')
        explicit_total=re.search(r'試塗\s*(?:共|合計)\s*('+NUM+r')\s*次|(?:共|合計)試塗\s*('+NUM+r')\s*次',ts)
        retry_count=infer_retry_count(lasttext,obs,final,terminal,chosen,flags)
        if explicit_total:
            k=number(explicit_total.group(1) or explicit_total.group(2))
            if k>=nmax: n=float(k); basis=explicit_total.group()
        elif retry_count is not None:
            suggested=float(retry_count); lower=suggested; method='合理推定'; basis=f'第{nmax}次NG＋調整再試＋本筆試塗結果OK；未見額外試塗，推定第{retry_count}次；自動納入統計'
        elif nmax and terminal and not (pending and (not final or (final=='OK' and obs[nmax].get('res')=='NG' and not chosen))) and (not chosen or chosen<=nmax):
            n=float(nmax); basis=f'最高明示試塗序次：第{nmax}次；'+('退料/結束' if e['hard_closed'] else '有結束結果')
        elif (not nmax and not e['final'] and len(e['rows'])==1 and terminal
              and (e['plain']=='OK' or (e['plain']=='NG' and production=='退料'))
              and not RETRY.search(ts) and not re.search(r'後續試塗|再次試塗|多次試塗|反覆試塗|重複試塗',ts)
              and single_measurement_set(ts)):
            suggested=1.; lower=1.; inferred_first=e['plain']; method='合理推定'; basis='單筆試塗結果及量測（含正背面），未見再試；自動納入統計'
        elif nmax: basis=f'已記錄第{nmax}次，未能確認結束/總次數'
        # V30: actual observed count is not contingent on OK/NG or production closure.
        # Keep previously agreed retry inference; only fill unresolved counts from evidence.
        if pd.isna(n) and pd.isna(suggested):
            mapping,synthetic=actual_attempts(e); nmax=max(obs,default=0)
            if nmax and set(obs)==set(range(1,nmax+1)) and not any('次結果衝突' in f for f in flags):
                suggested=float(nmax); lower=suggested; method='合理推定'; basis='依實際試塗紀錄；已搜尋資料範圍，無可連結後續紀錄；不將再試指示計次'
                first=obs.get(1,{}).get('res',''); inferred_first=first
                latest=obs[nmax].get('res','')
                # Latest measured ordinal outranks an earlier generic summary.
                if END_SWITCH.search(lasttext): final='NG'; production='推定退料'; final_basis='換色生產後續訂單；依現場規則推定退料及NG'
                elif RETURN.search(current_trial_text(lasttext)): final='NG'; production='退料'; final_basis='備註明示留板/退料'
                elif NO_PRODUCTION.search(current_trial_text(lasttext)): final=latest or 'NG'; production='暫緩投產' if '暫緩投產' in lasttext else '不投產'; final_basis='末次紀錄及生產指示'
                elif latest:
                    final=latest; final_basis='最後實際試塗紀錄；未見後續'
                    if final=='OK': production='可投產' if PRODUCTION_OK.search(lasttext) or APPROVAL.search(lasttext) else UNKNOWN
                    else: production=UNKNOWN
                if final: flags.discard('最終結果待確認')
                if END_SWITCH.search(lasttext): flags.add('首次NG及最終退料/NG依紀錄推定')
                for f in list(flags):
                    if '矛盾' in f and (latest or END_SWITCH.search(lasttext)): flags.discard(f)
                if not synthetic: n=suggested; suggested=np.nan; method='明確紀錄'; basis='明示試塗序次及量測；無可連結後續紀錄'
            # Production recoat after a different initial trial remains unresolved as agreed.
            if e['order'] and any(v is not e and v['order']==e['order'] and v['top']==e['top'] and v['date']==e['date'] and ((nmax<=1 and RETRY.search(ts) and re.search(r'因生產時.*(?:刮傷|缺陷).*再覆塗',v['rows'][0][REMARK])) or (re.search(r'因生產時.*(?:刮傷|缺陷).*再覆塗',ts) and max(v['obs'],default=0)<=1 and RETRY.search(v['rows'][0][REMARK]))) for v in events):
                n=np.nan; suggested=np.nan; method='待確認'; basis='原試塗與生產異常覆塗之事件歸屬待確認'; flags.add('試塗次數待確認')
                if '暫緩投產' in lasttext: production='暫緩投產'
                elif RETRY.search(lasttext): final=''; final_basis='原試塗與後續覆塗歸屬待確認'; flags.add('最終結果待確認')
        if reviewed_r13 and nmax==2:
            n=np.nan; suggested=2.; lower=2.; method='合理推定'; basis='R13人工審議：同日同訂單同批號，兩筆實際試塗；後續覆塗納入同事件'; first='NG'; final='NG'; production='暫緩投產'; final_basis='末筆試塗NG及暫緩投產'; flags.discard('最終結果待確認')
        # Preserve source row-to-attempt association for fault frequency (including unnumbered actual trials).
        for rr in rows:
            if rr['事件編號']==e['id']:
                inferred_n=next((k for k,v in obs.items() if v.get('inferred') and any(t.startswith(f"Excel列{rr['原始列號']}：") for t in v['text']) and not markers(rr[REMARK])),None)
                rr['推定試塗序次']=inferred_n
        if first=='NG' and final=='OK' and (pd.isna(lower) or lower<2): lower=2.; basis+='；首試NG、最終OK，至少2次'
        if pd.notna(n):
            if pd.notna(lower) and n<lower: n=np.nan; flags.add('次數與結果矛盾')
            else: lower=n; method='明確紀錄'; flags.discard('試塗次數待確認')
        if not nmax and (e['plain'] or e['final']) and pd.isna(lower): lower=1.
        if pd.isna(n): flags.add('試塗次數待確認')
        if not first: flags.add('首次結果待確認')
        else: flags.discard('首次結果待確認')
        # A nonterminal ordinal NG is an observation, not a final result.
        # Final result determined above; retry wording alone is not a terminal decision.
        # Generic OK alone is not automatically first-pass OK. A deviation with acceptance is distinct.
        # Earlier NG is not evidence of a final concession when an explicit OK and selected trial exist.
        special=bool(production=='特採投產' or (APPROVAL.search(ts) and DEVIATION.search(ts) and not (final=='OK' and chosen)))
        if special and not END_SWITCH.search(lasttext) and not (first=='OK' and nmax>=2 and final=='NG' and obs.get(nmax,{}).get('res')=='NG'):
            flags.add('特採/條件放行待核對')
            if first=='OK' and (nmax<=1 or re.search(r'第一次.{0,75}(?:同意|暫留)',ts)): first='特採待確認'
            if final=='OK': final='特採待確認'; production='特採待確認'; final_basis+='；條件放行待核對'
            if inferred_first=='OK': inferred_first='特採待確認'
        # Use the inferred value in the canonical event table, not only a chart copy.
        # This keeps all Tasks, Excel and Word consistent; preserve provenance and reviewability.
        if method=='合理推定' and pd.notna(suggested):
            n=suggested; lower=suggested
            if not first: first=inferred_first
            flags.discard('試塗次數待確認')
            if first: flags.discard('首次結果待確認')
            flags.add('單次試塗合理推定（已納入統計）' if suggested==1 else '再試次數合理推定（已納入統計）')
        # R19: raw ordinal is a label, NOT a count for a fragment beginning at 第3次 etc.
        # Count observed distinct ordinals once; keep original source ordinal in details and links.
        # Do not manufacture missing attempts in a PASS/episode that starts mid-sequence.
        raw_ordinals=sorted(obs)
        ordinal_map={k:k for k in raw_ordinals}
        if raw_ordinals and raw_ordinals[0]>1 and not explicit_total:
            ordinal_map={k:i+1 for i,k in enumerate(raw_ordinals)}
            n=float(len(raw_ordinals)); lower=n; suggested=np.nan; method='合理推定'
            basis='R19原始次序'+','.join(map(str,raw_ordinals))+'；僅計本事件實際不重複試塗紀錄，不補計前段次序'
            first=obs[raw_ordinals[0]].get('res',''); inferred_first=first
            flags.discard('試塗次數待確認'); flags.discard('首次結果待確認')
            if not first: flags.add('首次結果待確認')
            flags.add('原始試塗序次非1開始；依本事件實際紀錄計次，原始次序保留')
            chosen=ordinal_map.get(chosen,0)
        for rr in rows:
            if rr['事件編號']==e['id']:
                rr['原始次序對照']=json.dumps(ordinal_map,ensure_ascii=False)
                if pd.notna(rr.get('推定試塗序次')):
                    rr['推定試塗序次']=ordinal_map.get(rr['推定試塗序次'],rr['推定試塗序次'])
        durs=[r[MIN] for r in e['rows'] if not r['_handover']]; valid=[v for v in durs if pd.notna(v)]
        downtime=sum(valid) if len(valid)==len(durs) and valid else np.nan
        if pd.isna(downtime): flags.add('停機時間不完整')
        if pd.isna(e['date']): flags.add('日期無效')
        # Detect overlapping intervals inside events; no auto double count in this case.
        intervals=[]
        for r in e['rows']:
            if pd.notna(r[DATE]) and pd.notna(r['_clock']) and pd.notna(r['_end']):
                start=r[DATE].value//60000000000+int(r['_clock']); end=r[DATE].value//60000000000+int(r['_end']); end+=1440 if end<start else 0; intervals.append((start,end))
        intervals.sort()
        if any(b[0]<a[1] for a,b in zip(intervals,intervals[1:])): downtime=np.nan; flags.add('停機區間重疊，需確認')
        tags=[k for k,v in REASONS.items() if re.search(v,current_trial_text(ts),re.I)]
        reason=' / '.join(tags)
        repeat='是' if (pd.notna(lower) and lower>=2) or (pd.notna(n) and n>=2) else ('否' if n==1 else UNKNOWN)
        result.append({'事件編號':e['id'],DATE:e['date'],'線別':'43CP','訂單號碼':e['order'],'訂單類型':order_type,'PASS類別':('跨PASS ('+' / '.join('第'+x+'PASS' for x in sorted(e['passes']))+')') if len(e.get('passes',set()))>1 else ('第'+e['pass']+'PASS') if e['pass'] else ('單PASS' if e['actual']=='單PASS' else 'PASS待確認' if order_type==MULTI else '一般'), '底漆代碼':e['primer'],'面漆代碼':e['top'],'塗料批號':' / '.join(sorted(e['batches'])),'PVF判定依據':' / '.join(sorted(e['evidence'])),'實際試塗方式':e['actual'],'PASS變更':e['changed'],'試塗次數':n,'推定試塗次數':suggested,'推定首次結果':inferred_first,'次數判定方式':method,'次數判定依據':basis,'已知至少次數':lower,'首次試塗結果':first or UNKNOWN,'最終試塗結果':final or UNKNOWN,'生產判定':production,'最終結果判定依據':final_basis,'採用試塗次序':chosen or np.nan,'重複試塗':repeat,MIN:downtime,'異常標籤':reason,'主要異常':UNKNOWN,'調整方式':'','異常現象':'','異常原因':'','資料狀態':'待確認' if flags else '已確認','確認事項':'；'.join(sorted(flags)), '納入分析':True,'來源筆數':len(e['rows']),'原始列號':', '.join(str(r['原始列號']) for r in e['rows']),REMARK:ts})
        for k,v in sorted(obs.items()): detail.append({'事件編號':e['id'],'試塗序次':ordinal_map.get(k,k),'原始試塗序次':k,'紀錄結果':v['res'] or UNKNOWN,'結果判定方式':'依紀錄合理推定' if v.get('inferred') else ('明確紀錄' if v['res'] else '未註明'),'原始片段':'\n'.join(v['text'])})
    cols=['事件編號',DATE,'線別','訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','PVF判定依據','實際試塗方式','PASS變更','試塗次數','推定試塗次數','推定首次結果','次數判定方式','次數判定依據','已知至少次數','首次試塗結果','最終試塗結果','生產判定','最終結果判定依據','採用試塗次序','重複試塗',MIN,'異常標籤','主要異常','調整方式','異常現象','異常原因','資料狀態','確認事項','納入分析','來源筆數','原始列號',REMARK]
    # Public data and audit are scoped exclusively to PVF trial events.
    # Full 43CP rows and global batch index are internal lookup data only.
    links=pd.DataFrame(rows,columns=['事件編號','原始列號','工作表','Source_File',DATE,'開始時間','結束時間',MIN,'計入試塗停機','停機代號說明',REMARK,'PVF判定依據','批號比對來源列號','連結方式','推定試塗序次','原始次序對照'])
    candidate_df=pd.DataFrame(candidates,columns=['原始列號',DATE,MIN,REMARK,'PVF判定依據','判定'])
    candidate_df=candidate_df[candidate_df['PVF判定依據'].fillna('').ne('')].copy()
    used=links['PVF判定依據'].fillna('').str.split(' / ')
    audit={'PVF試塗案件數':len(result),'PVF試塗來源紀錄筆數':len(links),'PVF自動合併紀錄筆數':max(0,len(links)-len(result)), 'PVF待確認案件數':sum(r['資料狀態']=='待確認' for r in result),'PVF其他待核對試塗紀錄筆數':len(candidate_df),**{k+'辨識筆數':int(used.map(lambda x:k in x).sum()) for k in identified}}
    return pd.DataFrame(result,columns=cols),pd.DataFrame(detail,columns=['事件編號','試塗序次','原始試塗序次','紀錄結果','結果判定方式','原始片段']),links,candidate_df,audit


# V13: concise operational view; full evidence and derived columns remain internal.
EVENT_MAIN_COLUMNS=['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','試塗次數','首次試塗結果','最終試塗結果','生產判定',MIN,'異常標籤','資料狀態','確認事項','納入分析']

# R17: event-level counts and batch-level observations have distinct denominators.
def trial_ledger(events, details, links):
    columns=['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','改善階段','試塗序次','原始試塗序次','面漆代碼','本次面漆批號','試塗結果','結果依據','批號判定','原始列號','試塗證據','納入批號統計']
    out=[]
    for _,e in events.iterrows():
        eid=e['事件編號']; ds=details[details['事件編號'].eq(eid)]; ls=links[links['事件編號'].eq(eid)]
        count=pd.to_numeric(e['試塗次數'],errors='coerce')
        if pd.isna(count): continue
        for n in range(1,int(count)+1):
            q=ds[ds['試塗序次'].eq(n)]; fragments='\n'.join(q['原始片段'].astype(str)); refs=set(int(x) for x in re.findall(r'Excel列(\d+)：',fragments))
            matched=ls[ls['原始列號'].isin(refs)]
            if matched.empty and int(count)==1:
                actual=ls[ls[REMARK].map(lambda t: measured(t) and not pure_handover(t))]
                if len(actual)==1: matched=actual
            # Use source-row pairing, not the aggregate event batch or a previous job's batch.
            tops=set(norm(e['面漆代碼']).split(' / ')); pairs=set(); ambiguous=False
            for _,r in matched.iterrows():
                t=r[REMARK]; rt=set(paint_codes(t)[1].split(' / '))-{''}; use=rt & tops
                if len(use)!=1: ambiguous=True; continue
                code=next(iter(use)); bs={b for b,c in batch_pairs(t) if c==code}
                if len(bs)!=1: ambiguous=True; continue
                pairs.add((code,next(iter(bs))))
            valid=bool(len(pairs)==1 and not ambiguous)
            code,batch=next(iter(pairs)) if valid else (norm(e['面漆代碼']), '')
            if valid: bstatus='來源列明示批號'
            elif len(pairs)>1: bstatus='多批號／批號衝突，待核對'
            else: bstatus='批號未能逐次確認'
            res=q.iloc[0]['紀錄結果'] if len(q)==1 else UNKNOWN
            rb=q.iloc[0]['結果判定方式'] if len(q)==1 else '無逐次結果證據'
            if int(count)==1 and matched.shape[0]==1 and res==UNKNOWN:
                res=e['首次試塗結果']; rb='單次事件結果'
            if n==1 and e['首次試塗結果'] in ['OK','NG','特採','特採待確認'] and res!=e['首次試塗結果']:
                res=e['首次試塗結果']; rb='事件首次結果（含人工確認）'
            # Do not assign final event status to an unobserved last attempt: selected earlier trial can differ.
            out.append({'事件編號':eid,DATE:e[DATE],'訂單號碼':e['訂單號碼'],'訂單類型':e['訂單類型'],'PASS類別':('第'+pass_info(matched.iloc[0][REMARK])[0]+'PASS' if len(matched)==1 and pass_info(matched.iloc[0][REMARK])[0] else 'PASS未明（跨PASS事件）' if str(e['PASS類別']).startswith('跨PASS') else e['PASS類別']),'改善階段':e.get('改善階段',''),'試塗序次':n,'原始試塗序次':q.iloc[0].get('原始試塗序次',n) if len(q)==1 else np.nan,'面漆代碼':code,'本次面漆批號':batch,'試塗結果':res,'結果依據':rb,'批號判定':bstatus,'原始列號':', '.join(map(str,matched['原始列號'].tolist())),'試塗證據':fragments or ('\n'.join(matched[REMARK].astype(str)) if not matched.empty else '次數已判定，缺逐次來源證據'),'納入批號統計':valid})
    return pd.DataFrame(out,columns=columns)

def batch_trial_summary(ledger):
    cols=['面漆代碼','本次面漆批號','使用案件數','試塗次數','OK次數','NG次數','其他或未確認次數','OK比例(%)']
    rows=[]
    for (code,batch),g in ledger[ledger['納入批號統計'].eq(True)].groupby(['面漆代碼','本次面漆批號'],sort=True):
        ok=int(g['試塗結果'].eq('OK').sum()); ng=int(g['試塗結果'].eq('NG').sum())
        rows.append(dict(zip(cols,[code,batch,g['事件編號'].nunique(),len(g),ok,ng,len(g)-ok-ng,round(ok/(ok+ng)*100,2) if ok+ng else np.nan])))
    return pd.DataFrame(rows,columns=cols)

def event_main_view(d):
    return d[[c for c in EVENT_MAIN_COLUMNS+['人工確認狀態','人工確認','改善階段'] if c in d.columns]].copy()

def unknown_count_view(d):
    cols=[*EVENT_MAIN_COLUMNS,'人工確認狀態','人工確認','已知至少次數','次數判定依據','原始列號',REMARK]
    return d.loc[d['試塗次數'].isna(),[c for c in cols if c in d.columns]].sort_values(DATE).copy()

def event_export_tables(d):
    return {'試塗次數已確認案件':event_main_view(d[d['試塗次數'].notna()]),'試塗次數待確認案件':unknown_count_view(d),'試塗案件完整稽核':d.copy()}

def ensure_outcome_columns(d):
    # Older session/editor frames may predate V8. Missing is unknown, never NG/OK.
    defaults={'最終試塗結果':UNKNOWN,'生產判定':UNKNOWN,'最終結果判定依據':'缺少欄位，待確認','採用試塗次序':np.nan}
    missing=[c for c in defaults if c not in d.columns]
    if missing:
        d=d.copy()
        for c in missing: d[c]=defaults[c]
    return d

def normalize_edits(d):
    d=ensure_outcome_columns(d).copy(); d[DATE]=d[DATE].map(parse_date)
    for col in ('底漆代碼','面漆代碼'):
        if col in d:
            d[col]=d[col].map(lambda value:' / '.join(c.strip() for c in norm(value).split(' / ') if valid_material_code(c)))
    for c in ['試塗次數','已知至少次數',MIN]: d[c]=pd.to_numeric(d[c],errors='coerce')
    for c in ['試塗次數','已知至少次數']: d.loc[(d[c]<1)|(d[c]%1!=0),c]=np.nan
    d.loc[d[MIN]<0,MIN]=np.nan
    # Exact manually corrected count takes precedence; then lower bound.
    exact=d['試塗次數'].notna(); d.loc[exact,'已知至少次數']=d.loc[exact,'試塗次數']
    d['重複試塗']=np.select([d['已知至少次數'].ge(2),d['試塗次數'].eq(1)],['是','否'],default=UNKNOWN)
    return d


def metrics(d):
    d=ensure_outcome_columns(d)
    n=len(d); valid=d['試塗次數'].dropna(); first=d['首次試塗結果']; f=first.isin(['OK','NG','特採','特採待確認']); r=d['重複試塗'].isin(['是','否']); t=d[MIN].dropna(); order=d['訂單號碼'].fillna('').astype(str).str.strip(); pct=lambda x,y: 100*x/y if y else np.nan
    o={'訂單數':order[order.ne('')].nunique(),'試塗案件數':n,'試塗次數確認件數':len(valid),'首次結果確認件數':int(f.sum()),'重複試塗確認件數':int(r.sum()),'有效停機紀錄件數':len(t),'首次試塗合格率 (%)':pct(first.eq('OK').sum(),f.sum()),'重複試塗率 (%)':pct(d['重複試塗'].eq('是').sum(),r.sum())}
    final=d['最終試塗結果']; prod=d['生產判定']; final_valid=final.isin(['OK','NG','特採']); return_valid=prod.isin(['退料','推定退料','可投產','特採投產']); returns=prod.isin(['退料','推定退料']);
    o.update({'最終結果確認件數':int(final_valid.sum()),'退料判定確認件數':int(return_valid.sum()),'明示退料件數':int(prod.eq('退料').sum()),'推定退料件數':int(prod.eq('推定退料').sum()),'試塗最終合格率 (%)':pct(final.eq('OK').sum(),final_valid.sum()),'試塗退料率 (%)':pct(returns.sum(),return_valid.sum())})
    for label,mask in [('1次',valid.eq(1)),('2次',valid.eq(2)),('3次',valid.eq(3)),('≥4次',valid.ge(4))]: o[label+'案件數']=int(mask.sum()); o[label+'比例 (%)']=pct(mask.sum(),len(valid))
    o['次數未確認案件數']=n-len(valid); o['次數未確認比例 (%)']=pct(n-len(valid),n)
    o.update({'總停機時間 (hr)':t.sum()/60 if len(t) else np.nan,'平均停機時間 (min)':t.mean(),'停機時間中位數 (min)':t.median(),'最長停機時間 (min)':t.max(),'待確認案件數':int(d['資料狀態'].ne('已確認').sum()),'特採待核對案件數':int(first.isin(['特採','特採待確認']).sum())}); return o


def grouped(d,keys):
    data=[]
    for k,g in d.groupby(keys,dropna=False,sort=True):
        k=k if isinstance(k,tuple) else (k,); data.append(dict(zip(keys,k))|metrics(g))
    return pd.DataFrame(data)


def excel_bytes(tables):
    buf=io.BytesIO()
    with pd.ExcelWriter(buf,engine='openpyxl') as w:
        for name,d in tables.items():
            if not isinstance(d,pd.DataFrame): continue
            d=d.copy(); d=d.replace([np.inf,-np.inf],np.nan)
            compact=any('\n' in str(c) for c in d.columns)
            if compact:
                for c in d.columns[2:]: d[c]=d[c].astype(object).where(d[c].notna(),'—')
            # Avoid formula injection from source remarks.
            for c in d.select_dtypes(include=['object','string']).columns: d[c]=d[c].map(lambda v: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v)
            d.to_excel(w,sheet_name=name[:31],index=False); ws=w.sheets[name[:31]]; ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
            from openpyxl.styles import Font,PatternFill,Alignment
            for cell in ws[1]:
                cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='244A68')
                if compact: cell.alignment=Alignment(wrap_text=True,vertical='center',horizontal='center')
            if compact: ws.row_dimensions[1].height=54
            for col in ws.columns:
                letter=col[0].column_letter; ws.column_dimensions[letter].width=(18 if col[0].column==1 else 32 if col[0].column==2 else 27) if compact else min(48,max(12,len(str(col[0].value))*2+2))
                for cell in col[1:]:
                    if isinstance(cell.value,float): cell.number_format='0.##'
    return buf.getvalue()

KPI=['訂單數','試塗案件數','首次試塗合格率 (%)','重複試塗率 (%)','總停機時間 (hr)','平均停機時間 (min)','停機時間中位數 (min)','最長停機時間 (min)']
RATES=['首次試塗合格率 (%)','重複試塗率 (%)']+[x+'比例 (%)' for x in BUCKETS]+['試塗最終合格率 (%)','試塗退料率 (%)']
TIME=['平均停機時間 (min)','停機時間中位數 (min)','最長停機時間 (min)']
NAMES=['訂單數','試塗案件數','試塗次數確認件數','首次結果確認件數','重複試塗確認件數','有效停機紀錄件數']+RATES+['最終結果確認件數','退料判定確認件數','明示退料件數','推定退料件數','總停機時間 (hr)']+TIME+['待確認案件數','特採待核對案件數']
COLORS=['#637b91','#287eae','#188374','#d89b41','#c56b61']

def fmt(x):
    if pd.isna(x): return '—'
    if isinstance(x,(int,float,np.number)): return f'{x:,.2f}'.rstrip('0').rstrip('.') if float(x)%1 else f'{x:,.0f}'
    return str(x)

def compare(d,phases,group=None):
    result=[]
    groups=[('',d)] if group is None else list(d.groupby(group,dropna=False))
    for name,g in groups:
        vals={p:metrics(g[g['改善階段']==p]) for p in phases}
        for k in NAMES:
            row={'評估指標':k}
            if group: row[group]=name
            row.update({p:vals[p][k] for p in phases})
            for i,j in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
                x,y=vals[phases[i]][k],vals[phases[j]][k]; label=f'{phases[i]} → {phases[j]}'
                row[label+' 變化率 (%)']=relative_change(x,y) if k in RATES or k in TIME else np.nan
            result.append(row)
    return pd.DataFrame(result)

def savings(d,phases):
    work=d[d[MIN].notna()].copy(); work=work[~work['PASS類別'].eq('PASS待確認')]; work['比較群組']=np.where(work['訂單類型'].eq(NORMAL),NORMAL,work['PASS類別']); rows=[]
    for pair in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
        a,b=[phases[i] for i in pair]
        for key,g in work.groupby('比較群組'):
            before=g.loc[g['改善階段'].eq(a),MIN]; after=g.loc[g['改善階段'].eq(b),MIN]
            rows.append({'比較階段':a+' → '+b,'比較群組':key,'改善前有效件數':len(before),'改善後有效件數':len(after),'改善前平均(min)':before.mean(),'改善後平均(min)':after.mean(),'預估節省(hr)':(before.mean()-after.mean())*len(after)/60 if len(before) and len(after) else np.nan})
    return pd.DataFrame(rows)

def paint_comparison(d,field,phases):
    rows=[]; d=d[d[field].fillna('').ne('')].copy(); d=d[~d[field].str.contains(' / ',regex=False,na=False)]
    for key,g in d.groupby(field):
        before,after=[metrics(g[g['改善階段']==p]) for p in [phases[0],phases[-1]]]; x=before[TIME[0]]; y=after[TIME[0]]
        rows.append({field:key,'改善前案件數':before['試塗案件數'],'改善後案件數':after['試塗案件數'],'改善前首次結果確認件數':before['首次結果確認件數'],'改善後首次結果確認件數':after['首次結果確認件數'],'改善前有效停機紀錄件數':before['有效停機紀錄件數'],'改善後有效停機紀錄件數':after['有效停機紀錄件數'],'改善前首次合格率 (%)':before[RATES[0]],'改善後首次合格率 (%)':after[RATES[0]],'首次合格率變化率 (%)':relative_change(before[RATES[0]],after[RATES[0]]),'改善前平均停機(min)':x,'改善後平均停機(min)':y,'平均停機改善率 (%)':(x-y)/x*100 if pd.notna(x) and x>0 else np.nan})
    return pd.DataFrame(rows)

# V18: independent extraction of documented abnormalities from every observed trial.
LAYERS=['面漆','底漆','背底漆','背面漆','正面（層別未明）','背面（層別未明）','製程因素','塗層未確認']
LAYER_RE=re.compile(r'背(?:面)?底漆|背底(?![漆膜])|背底(?=膜厚)|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面')
# Specific defects precede generic fallback; preserve the exact matched words.
SURFACE_DEFECTS={
 '髮絲紋':r'髮絲(?:紋路|紋)?','顆粒感':r'顆粒(?:感)?','氣泡':r'氣泡|起泡',
 '火山孔':r'火山孔','針孔':r'針孔','游痕':r'游痕|遊痕','水痕':r'水痕',
 '龜裂':r'龜裂|裂紋','輥痕':r'輥痕|滾輪痕','壓痕':r'壓痕','刮傷':r'刮傷|劃傷',
 '浮色':r'浮色','污染':r'污染','塗膜不均':r'(?:塗抹|塗膜|塗裝)[^,，。;；/\n]{0,5}?不均',
 '縮孔':r'縮孔','橘皮':r'橘皮|橙皮','流掛':r'流掛','露底':r'露底',
}
SURFACE_UNKNOWN='表面樣態不佳（缺陷未註明）'
FAULTS={
 '膜厚不足':r'(?:膜厚|總膜厚)[^,，。;；/\n]{0,12}?(?:不足|過低|偏低|低於下限)',
 '膜厚過高':r'(?:膜厚|總膜厚)[^,，。;；/\n]{0,12}?(?:過高|偏高|超過|超標|高於上限)|覆塗\s*\d+(?:\.\d+)?\s*um\s*過高',
 '膜厚異常（方向未註明）':r'膜厚(?:不符|異常|NG)',
 '色差異常':r'色差[^,，。;；/\n]{0,20}?(?:過大|不符|超規|超過|異常|明顯|NG|有落差)|偏色',
 '光澤不足':r'光澤[^,，。;；/\n]{0,15}?(?:不足|過低|偏低|低於下限)',
 '光澤過高':r'光澤[^,，。;；/\n]{0,18}?(?:過高|偏高|超過|超標)',
 '光澤異常（方向未註明）':r'光澤(?:不符|異常|NG)|(?:試塗結果\s*[:：]?\s*NG\s*[/／]\s*)?正面光澤(?=經詢[^,，。;；/\n]{0,45}同意光澤上限)',
 '流動性不佳':r'流動性(?:不佳|差|異常)', '漆盤溢出':r'漆盤[^,，。;；/\n]{0,15}溢出',
 '黏度過高':r'(?:黏度|粘度)[^,，。;；/\n]{0,10}?(?:過高|偏高)',
 '黏度過低':r'(?:黏度|粘度)[^,，。;；/\n]{0,10}?(?:過低|偏低|不足)',
 '黏度異常（方向未註明）':r'(?:黏度|粘度)\s*(?:異常|NG|不符)',
 **SURFACE_DEFECTS,
 SURFACE_UNKNOWN:r'(?:表面(?:品質|樣態|外觀)?|樣態|輥面)(?:與前次生產)?(?:也)?\s*(?:不佳|不良|NG|異常|不符)|輥面樣態不佳',
 'MEK耐溶劑異常':r'MEK[^,，。;；/\n]{0,26}?(?:NG|見底漆|脫漆|試驗差)',
 '鉛筆硬度異常':r'鉛筆硬度[^,，。;；/\n]{0,20}?NG',
 '物性異常（項目未註明）':r'物性(?:不符|異常|NG)',
 '塗料不相容':r'不相容','塗料異常（項目未註明）':r'油漆異常|塗料異常',
 '輥輪異常':r'輥輪[^,，。;；/\n]{0,8}?(?:異常|損傷)',
 '電腦色差板異常':r'電腦色差板異常','設備異常（項目未註明）':r'設備異常',
 '冷卻水壓不足':r'水壓不足','導板掉落':r'導板掉落','邊波':r'邊波(?:產出)?NG',
}
PROCESS_FAULTS={'輥輪異常','電腦色差板異常','設備異常（項目未註明）','冷卻水壓不足','導板掉落','邊波','漆盤溢出'}
FAULT_RE={k:re.compile(v,re.I) for k,v in FAULTS.items()}
FAULT_COLUMNS=['事件編號','試塗序次','試塗階段','試塗結果','案件最終判定','生產判定','異常塗層','層別判定','塗料代碼','塗料批號','異常內容','異常角色','關聯異常','同段處置紀錄','匹配詞','原始列號','判定依據']

def layer_name(token):
    if token in ('背底','背底漆','背面底漆'): return '背底漆'
    if token in ('背面漆','背漆'): return '背面漆'
    if token=='背面': return '背面（層別未明）'
    if token=='正面': return '正面（層別未明）'
    if token in ('正面漆','面漆'): return '面漆'
    return '底漆'


def layer_materials(event, source):
    """Explicit labels and nearest code/batch only; never assign front batch to rear."""
    pairs={l:set() for l in LAYERS}; codes={l:set() for l in LAYERS}
    for _,r in source.iterrows():
        t=r[REMARK]
        for _,_,code,layer in material_mentions(t):
            if layer in codes:
                codes[layer].add(code)
                pairs[layer].update(b for b,c in batch_pairs(t) if c==code)
    for layer,col in [('面漆','面漆代碼'),('底漆','底漆代碼')]:
        codes[layer].update(c for c in norm(event.get(col,'')).split(' / ') if c)
    return {l:(' / '.join(sorted(codes[l])),' / '.join(sorted(pairs[l]))) for l in LAYERS}


def explicit_material_scope(text):
    """A paint declaration is evidence of the tested layer, not proof of material root cause."""
    layers=set(); unresolved=False
    for _,_,_,lay in material_mentions(text):
        if lay in ('面漆','底漆','背底漆','背面漆'): layers.add(lay)
        else: unresolved=True
    return layers,unresolved


def single_trial_layer(text, materials, src):
    layers,unresolved=explicit_material_scope(text)
    if unresolved:
        codes={m.group().upper() for m in PAINT.finditer(text)}
        if not layers and len(codes)==1 and next(iter(codes)).startswith('PNBCE') and materials['面漆'][0]==next(iter(codes)) and not any(materials[l][0] for l in ('底漆','背底漆','背面漆')) and not re.search(r'背(?:面)?(?:漆|底漆)?\s*[:：]?\s*(?:PN|PS|TSB)',text,re.I): return '面漆'
        return None
    if len(layers)==1: return next(iter(layers))
    if layers: return None
    # For a continuation without a paint declaration, use event scope only if unique.
    declared=set(); uncertain=False
    for t in src[REMARK]:
        ls,u=explicit_material_scope(t); declared.update(ls); uncertain|=u
    actual={l for l in ('面漆','底漆','背底漆','背面漆') if materials[l][0]}
    return next(iter(declared)) if len(declared)==1 and not uncertain and actual==declared else None


def fault_segments(text):
    """Observed ordinal headings, including 試1, 第一次:膜厚不足. Ignore prospective instructions."""
    starts=[]
    for m in ORD.finditer(text):
        tail=text[m.end():]; prefix=text[max(0,m.start()-18):m.start()]
        if re.search(r'(?:指示以|採用|依|以|預計|預定|若|待|準備)\s*$',prefix): continue
        if not re.match(r'\s*(?:[:(\[]|試塗(?:結果|\s*\d)|OK|NG)',tail,re.I): continue
        if re.match(r'\s*條件',tail): continue
        starts.append((m.start(),number(m.group(1) or m.group(2))))
    if not starts: return [(None,text)]
    out=[(None,text[:starts[0][0]])]
    for i,(s,n) in enumerate(starts): out.append((n,text[s:starts[i+1][0] if i+1<len(starts) else len(text)]))
    return out


def extract_faults(events, links, detail=None):
    """One event × observed attempt × layer × specific defect; unresolved ordinal is not a counted attempt."""
    rows=[]; assessments=[]
    observations={} if detail is None else {(r['事件編號'],r['試塗序次']):r['紀錄結果'] for _,r in detail.iterrows()}
    for _,event in events.iterrows():
        eid=event['事件編號']; src=links[links['事件編號'].eq(eid)]; materials=layer_materials(event,src); items=[]
        observed=sorted(int(n) for e,n in observations if e==eid and pd.notna(n))
        last=observed[-1] if observed else None
        for _,r in src.iterrows():
            if not bool(r.get('計入試塗停機',True)): continue
            scope_layer=single_trial_layer(r[REMARK],materials,src)
            ordinal_map=json.loads(r.get('原始次序對照') or '{}') if isinstance(r.get('原始次序對照'),str) else {}
            for n,segment0 in fault_segments(current_trial_text(r[REMARK])):
                if n is not None and str(n) in ordinal_map: n=ordinal_map[str(n)]
                if n is None and pd.notna(r.get('推定試塗序次')): n=int(r['推定試塗序次'])
                segment=re.sub(r'試塗\s*\([^)]*\)', '', segment0, flags=re.I)
                segment=re.sub(r'因第\s*\d+\s*pass[^。\n)]*', '', segment, flags=re.I)
                segment=re.sub(r'\d{1,2}/\d{1,2}試塗[^,，。\n]*退料','',segment)
                # A final header summary is not an extra numbered trial. Link only to corroborating last-trial evidence below.
                # Split the header at the final-result marker so earlier background does not become a final defect.
                pieces=[(n, '第'+str(n)+'次' if n is not None else '次序未註明',segment)]
                if n is None:
                    final=re.search(r'最終試塗結果\s*[:：]?',segment)
                    if final: pieces=[(None,'次序未註明',segment[:final.start()]),(None,'最終試塗（次序待核對）',segment[final.start():])]
                for trial,stage,seg in pieces:
                    action=[]
                    for am in re.finditer(r'(?:調整|調高|調降|更換|添加|關閉|移除|清洗|檢修|加設|退料|暫緩投產|同意生產|同意投產)[^,，。;；/\n&、]{0,38}',seg):
                        a=am.group().strip(' )]');
                        if a not in action: action.append(a)
                    for clause in re.split(r'[,，。;；\n/&、]+',seg):
                        clause=clause.strip()
                        if not clause or re.match(r'^(?:物性\s*:|用途\s*:|若|假如|預計)',clause): continue
                        if trial is None and stage=='次序未註明' and re.search(r'因生產時|因生產訂單|因前次生產|前一班[^,，]*缺陷|\d{1,2}/\d{1,2}試塗.*退料',clause): continue
                        if '彎曲' in clause and 'NG' not in clause: continue
                        matches=[]
                        for category,pattern in FAULT_RE.items():
                            for m in pattern.finditer(clause):
                                before=clause[:m.start()]; tail=clause[m.end():]
                                if re.search(r'(?:無|沒有|未出現|未發現|未見|無明顯|未有)[^,，。;；]{0,7}$',before): continue
                                if re.match(r'\s*(?:OK|正常|符合|已改善|消失|可接受)',tail,re.I): continue
                                if category in SURFACE_DEFECTS and re.search(r'龜裂\s*\d+T|脫漆\s*\d+T',clause,re.I) and 'NG' not in clause: continue
                                if category=='光澤過高' and re.search(r'勿超過|不得超過|不可超過|上限勿',m.group()): continue
                                if category=='刮傷' and re.search(r'是否可覆蓋|試覆塗前一班|因生產時',clause): continue
                                if category=='輥痕' and re.search(r'前一班輥痕缺陷|因生產訂單',clause): continue
                                matches.append((category,m))
                        for category,m in matches:
                            ls=list(LAYER_RE.finditer(clause[:m.end()])); layer='塗層未確認'; inferred=False
                            if ls:
                                near=ls[-1]; gap=clause[near.end():m.start()]
                                if near.start()<=m.start() and len(gap)<=32 and not re.search(r'\d+(?:\.\d+)?\s*(?:um|GU)|調整|添加|加溶劑|更換|確認|量測',gap,re.I):
                                    layer=layer_name(near.group())
                                    if re.search(r'導致|造成',gap): inferred=True
                            # Find known full/short paint code next to the defect, even on multi-layer trials.
                            if layer=='塗層未確認':
                                before=clause[:m.start()]
                                hits=[]
                                for lay,(codes,_) in materials.items():
                                    for code in codes.split(' / '):
                                        if code and re.search(r'(?:'+re.escape(code)+r'|(?<![A-Z0-9])'+re.escape(code[-4:])+r')[^,，。;；/\n]{0,12}$',before,re.I): hits.append(lay)
                                if len(set(hits))==1: layer=hits[0]; inferred=True
                            if category=='光澤異常（方向未註明）' and '正面光澤' in m.group(): layer='正面（層別未明）'; inferred=False
                            if category==SURFACE_UNKNOWN and layer=='塗層未確認' and trial is not None and re.search(r'正面漆[A-Z0-9]*\s*表面樣態不佳',r[REMARK],re.I): layer='面漆'; inferred=True
                            if category in PROCESS_FAULTS: layer='製程因素'; inferred=False
                            if layer=='塗層未確認' and scope_layer and not ls and not re.search(r'爐溫|線速|設備|輥輪|導板|水壓',clause) and category not in ('MEK耐溶劑異常','鉛筆硬度異常','物性異常（項目未註明）'):
                                layer=scope_layer; inferred=True
                            if category in ('膜厚不足','膜厚過高','膜厚異常（方向未註明）') and re.search(r'正面(?:漆)?總膜厚',clause): layer='正面（層別未明）'; inferred=False
                            targets=[(layer,inferred)]
                            if category not in PROCESS_FAULTS and re.search(r'正背面|正[、及與和]背面|正面[及與和]背面',clause[:m.start()]):
                                targets=[('面漆' if scope_layer=='面漆' else '正面（層別未明）',scope_layer=='面漆'),('背面（層別未明）',False)]
                            elif category not in PROCESS_FAULTS and layer!='塗層未確認' and len(ls)>=2 and re.fullmatch(r'\s*(?:及|與|和|跟|並)\s*',clause[ls[-2].end():ls[-1].start()]):
                                targets=list(dict.fromkeys([(layer_name(ls[-2].group()),False),(layer,inferred)]))
                            # Front-side result is not automatically top coat unless there is a unique top-coat test scope.
                            targets=[('面漆',True) if lay=='正面（層別未明）' and scope_layer=='面漆' and category not in ('膜厚不足','膜厚過高') else (lay,inf) for lay,inf in targets]
                            causal=list(re.finditer(r'導致|造成|引起|致使',clause)); role='異常現象'; related=[]
                            for cm in causal:
                                if m.end()<=cm.start():
                                    role='紀錄所述原因'; related.extend(k for k,mm in matches if mm.start()>=cm.end())
                                elif m.start()>=cm.end():
                                    related.extend(k for k,mm in matches if mm.end()<=cm.start())
                            if category==SURFACE_UNKNOWN and any(k in SURFACE_DEFECTS for k,_ in matches): continue
                            for lay,inf in targets:
                                t=trial; stg=stage
                                if t is None and event.get('試塗次數')==1 and stage!='最終試塗（次序待核對）': t=1; stg='第1次（單次推定）'
                                status=observations.get((eid,t),UNKNOWN)
                                if t==1 and status==UNKNOWN: status=event.get('首次試塗結果',UNKNOWN)
                                if t is None and stage.startswith('最終'): status=event.get('最終試塗結果',UNKNOWN)
                                code,batch=materials.get(lay,('',''))
                                items.append({'事件編號':eid,'試塗序次':t if t else np.nan,'試塗階段':stg,'試塗結果':status,'案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':'合理推定' if inf else '未確認' if '未明' in lay or lay=='塗層未確認' else '明示／製程','塗料代碼':code,'塗料批號':batch,'異常內容':category,'異常角色':role,'關聯異常':' / '.join(dict.fromkeys(related)),'同段處置紀錄':' / '.join(action),'匹配詞':m.group(),'原始列號':str(r['原始列號']),'判定依據':clause})
        merged={}
        def merge_evidence(a,b):
            for col in ['原始列號','判定依據','匹配詞','關聯異常','同段處置紀錄','異常角色']:
                a[col]=' ｜ '.join(dict.fromkeys(x for v in [a[col],b[col]] for x in str(v).split(' ｜ ') if x))
        for item in items:
            n=item['試塗序次']; k=(item['試塗階段'] if pd.isna(n) else int(n),item['異常塗層'],item['異常內容'])
            if k in merged: merge_evidence(merged[k],item)
            else: merged[k]=item
        for k in list(merged):
            if isinstance(k[0],int): continue
            match=[q for q in merged if isinstance(q[0],int) and q[1:]==k[1:]]
            # Only merge a final summary with the explicitly observed last ordinal. Never merge with first just because the defect repeats.
            if str(k[0]).startswith('最終'):
                match=[q for q in match if q[0]==last and (pd.isna(event.get('試塗次數')) or event.get('試塗次數')==last)]
            if len(match)==1:
                merge_evidence(merged[match[0]],merged[k]); del merged[k]
        # Generic surface descriptions in the same known attempt/layer are replaced by specific defects.
        for k in list(merged):
            if k[2]==SURFACE_UNKNOWN and any(q[:2]==k[:2] and q[2] in SURFACE_DEFECTS for q in merged):
                del merged[k]
        rows.extend(merged.values()); positive={k[1] for k in merged}
        allclean=bool(event.get('試塗次數')==1 and event.get('首次試塗結果')=='OK' and event.get('最終試塗結果')=='OK' and not merged)
        for layer in LAYERS:
            declared=single_trial_layer('',materials,src)
            assessments.append({'事件編號':eid,'異常塗層':layer,'可判定':layer in positive or (allclean and layer==declared)})
    return pd.DataFrame(rows,columns=FAULT_COLUMNS),pd.DataFrame(assessments,columns=['事件編號','異常塗層','可判定'])


def fault_comparison(events,faults,assess,phases):
    out=[]; ids=set(events['事件編號']); f=faults[faults['事件編號'].isin(ids)]
    pairs=list(f[['異常塗層','異常內容']].drop_duplicates().itertuples(index=False,name=None))
    for layer,category in pairs:
        for phase in phases:
            g=events[events['改善階段'].eq(phase)]; gi=set(g['事件編號'])
            valid=set(assess.loc[assess['異常塗層'].eq(layer)&assess['可判定']&assess['事件編號'].isin(gi),'事件編號'])
            hits=f.loc[f['異常塗層'].eq(layer)&f['異常內容'].eq(category)&f['事件編號'].isin(gi)]; bad=set(hits['事件編號'])
            valid|=bad
            eligible=g.loc[pd.to_numeric(g['試塗次數'],errors='coerce').gt(0),['事件編號','試塗次數']]
            denom=float(eligible['試塗次數'].sum()); known=hits[hits['試塗序次'].notna()].merge(eligible,on='事件編號',how='inner')
            known=known[known['試塗序次'].between(1,known['試塗次數'])]; freq_n=len(known)
            # Unknown layer/process is not an assessed coating population; use counts only.
            if layer not in ('面漆','底漆','背底漆','背面漆'): valid=set()
            out.append({'異常塗層':layer,'異常內容':category,'改善階段':phase,'異常案件數':len(bad),'已定位異常次數':int(hits['試塗序次'].notna().sum()),'次序待確認紀錄數':int(hits['試塗序次'].isna().sum()),'頻率分子':freq_n,'已知總試塗次數':int(denom),'已知次數案件數':len(eligible),'每百次試塗異常紀錄次數':100*freq_n/denom if denom else np.nan,'可判定案件數':len(valid),'全部案件數':len(gi),'異常資訊待確認件數':len(gi-valid) if layer in LAYERS[:4] else np.nan,'異常發生率 (%)':100*len(bad)/len(valid) if valid else np.nan})
    return pd.DataFrame(out,columns=['異常塗層','異常內容','改善階段','異常案件數','已定位異常次數','次序待確認紀錄數','頻率分子','已知總試塗次數','已知次數案件數','每百次試塗異常紀錄次數','可判定案件數','全部案件數','異常資訊待確認件數','異常發生率 (%)'])


def fault_summary(rt,phases):
    rows=[]
    for (layer,category),g in rt.groupby(['異常塗層','異常內容'],sort=False):
        rec={'異常塗層':layer,'異常內容':category}; rates={}
        for p in phases:
            a=g[g['改善階段'].eq(p)].iloc[0]; v=a['異常發生率 (%)']; rates[p]=v
            rec[p]=f'{fmt(v)}% ({int(a["異常案件數"])}/{int(a["可判定案件數"])})' if pd.notna(v) else '—'
        for i,j in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
            rec[f'{phases[i]}→{phases[j]} 變化率 (%)']=change_text(rates[phases[i]],rates[phases[j]])
        rows.append(rec)
    return pd.DataFrame(rows)


FOCUS_LAYERS = ('面漆','底漆')


def task5_summary(events, faults, assess, phases=()):
    """One management table: event counts, comparable layer-specific phase rates."""
    ids=set(events['事件編號'])
    f=faults[faults['事件編號'].isin(ids)].copy()
    cols=['異常塗層','異常項目','異常案件數','已定位異常次數','次序待確認紀錄數']+list(phases or ['整體期間'])+(['每百次頻率變化率 (%)','整體變化率 (%)'] if len(phases)>1 else [])
    rt=fault_comparison(events,f,assess,phases) if phases else fault_comparison(events.assign(改善階段='整體期間'),f,assess,['整體期間'])
    out=[]
    for (layer,cat),g in rt.groupby(['異常塗層','異常內容'],sort=False):
        row={'異常塗層':layer,'異常項目':cat,'異常案件數':int(f.loc[f['異常塗層'].eq(layer)&f['異常內容'].eq(cat),'事件編號'].nunique())}
        row['已定位異常次數']=int(g['已定位異常次數'].sum()); row['次序待確認紀錄數']=int(g['次序待確認紀錄數'].sum())
        rates=[]
        for phase in phases or ['整體期間']:
            r=g[g['改善階段'].eq(phase)].iloc[0]; v=r['異常發生率 (%)']; rates.append(v)
            row[phase]=(f'{fmt(v)}% ({int(r["異常案件數"])}/{int(r["可判定案件數"])})' if pd.notna(v) else '—')+f'｜{int(r["已定位異常次數"])}次'+(f'；待核{int(r["次序待確認紀錄數"])}筆' if r['次序待確認紀錄數'] else '')
        if len(phases)>1: row['每百次頻率變化率 (%)']=change_text(g.set_index('改善階段').loc[phases[0],'每百次試塗異常紀錄次數'],g.set_index('改善階段').loc[phases[-1],'每百次試塗異常紀錄次數'])
        if len(phases)>1: row['整體變化率 (%)']=change_text(rates[0],rates[-1])
        out.append(row)
    table=pd.DataFrame(out,columns=cols)
    if not table.empty:
        table=table.assign(_layer=table['異常塗層'].map({l:i for i,l in enumerate(LAYERS)})).sort_values(['_layer','異常案件數','異常項目'],ascending=[True,False,True]).drop(columns='_layer').reset_index(drop=True)
    return table,rt


def fault_pareto_fig(faults):
    """Known ordinal occurrences only. Both bars and cumulative line share 0–100% axis."""
    import plotly.graph_objects as go
    known=faults[faults['試塗序次'].notna()]
    p=known.groupby(['異常塗層','異常內容']).size().rename('發生次數').reset_index().sort_values(['發生次數','異常塗層','異常內容'],ascending=[False,True,True])
    f=go.Figure(); total=int(p['發生次數'].sum())
    if total:
        labels=(p['異常塗層']+'－'+p['異常內容']).tolist(); shares=p['發生次數']/total*100; cumulative=(p['發生次數'].cumsum()/total*100).clip(0,100); cumulative.iloc[-1]=100.0
        f.add_bar(x=labels,y=shares,name='異常占比',marker_color=p['異常塗層'].map(dict(zip(LAYERS,['#397fbe','#318b72','#9b79bc','#d99c43','#719cae','#ae8978','#7f8794','#a0a0a0']))).tolist(),text=[f'{fmt(v)}%<br>({int(n)}次)' for v,n in zip(shares,p['發生次數'])],textposition=['inside' if v>=15 else 'outside' for v in shares],textangle=0,cliponaxis=False,customdata=p['發生次數'].tolist(),hovertemplate='%{x}<br>異常占比：%{y:.2f}%<br>發生次數：%{customdata}次<extra></extra>')
        f.add_scatter(x=labels,y=cumulative,name='累積比例',mode='lines+markers+text',line=dict(color='#d89038'),marker=dict(color='#d89038'),text=[f'{fmt(v)}%' for v in cumulative],textposition=['bottom center' if v>=90 else 'top center' for v in cumulative],cliponaxis=False,hovertemplate='累積比例：%{y:.2f}%<extra></extra>')
        f.update_xaxes(type='category',categoryorder='array',categoryarray=labels)
    else: f.add_annotation(text='無可辨識試塗次序的異常',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    f.update_yaxes(range=[0,100],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='異常占比／累積比例 (%)')
    f.update_layout(meta={'pareto_percent':True})
    return f


def fault_compare_fig(rt,layer,phases,compact=False):
    import plotly.graph_objects as go
    f=go.Figure(); q=rt.copy() if layer is None else rt[rt['異常塗層'].eq(layer)].copy()
    q['項目']=q['異常塗層']+'－'+q['異常內容'] if layer is None else q['異常內容']
    order=q.groupby(['異常塗層','項目'])['異常案件數'].sum().reset_index(); order['_layer']=order['異常塗層'].map({'面漆':0,'底漆':1}).fillna(2); cats=order.sort_values(['_layer','異常案件數','項目'],ascending=[True,False,True])['項目'].tolist()
    for p,color in zip(phases,PHASE_COLORS):
        g=q[q['改善階段'].eq(p)].set_index('項目').reindex(cats); y=g['異常發生率 (%)']
        if compact and not y.notna().any(): continue
        text=[(f'{v:.2f}%（{int(k)}/{int(n)}件）' if compact else f'{fmt(v)}% ({int(k)}/{int(n)})｜{int(c)}次'+(f' +待核{int(u)}' if u else '')) if pd.notna(v) else '' for v,k,n,c,u in zip(y,g['異常案件數'],g['可判定案件數'],g['已定位異常次數'],g['次序待確認紀錄數'])]
        f.add_bar(y=cats,x=y,name=p,orientation='h',marker_color=color,text=text,textposition=['inside' if pd.notna(v) and v>=72 else 'outside' for v in y],cliponaxis=False,customdata=np.column_stack([g['異常案件數'],g['可判定案件數'],g['全部案件數']]),hovertemplate='%{y}<br>%{x:.2f}%<br>異常/可判定：%{customdata[0]:.0f}/%{customdata[1]:.0f}<br>全部案件：%{customdata[2]:.0f}<extra>%{fullData.name}</extra>')
    f.update_layout(barmode='group',bargap=.28,bargroupgap=.08); f.update_yaxes(categoryorder='array',categoryarray=cats[::-1],title='異常項目'); f.update_xaxes(range=[0,100],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='異常紀錄率');
    if not cats: f.add_annotation(text='無可比較異常紀錄',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    return f


def fault_count_fig(rt,phases):
    import plotly.graph_objects as go
    fig=go.Figure(); cats=rt.groupby('異常內容')['已定位異常次數'].sum().sort_values(ascending=False,kind='stable').index.tolist()
    for phase,color in zip(phases,['#ce7265','#318b72'] if len(phases)==2 else ['#ce7265','#dfa84e','#318b72']):
        g=rt[rt['改善階段'].eq(phase)].set_index('異常內容').reindex(cats)
        x=g['已定位異常次數'].where(g['全部案件數'].gt(0)); u=g['次序待確認紀錄數']
        texts=[f'{int(v)}次'+(f'（待核{int(k)}筆）' if k else '') if pd.notna(v) else '' for v,k in zip(x,u)]
        fig.add_bar(y=cats,x=x,orientation='h',name=phase,marker_color=color,text=texts,textposition='outside',customdata=np.column_stack([u,g['全部案件數']]),hovertemplate='%{y}<br>已定位：%{x}次<br>次序待核：%{customdata[0]}筆<br>全部案件：%{customdata[1]}件<extra>%{fullData.name}</extra>')
    mx=max(1,int(rt['已定位異常次數'].max())) if not rt.empty else 1
    fig.update_layout(barmode='group',meta={'fault_count':True}); fig.update_xaxes(range=[0,mx*1.65+1],dtick=max(1,int(np.ceil(mx/6))),title='已定位異常發生次數（次）'); fig.update_yaxes(categoryorder='array',categoryarray=cats[::-1]); return fig

def fault_frequency_fig(rt,phases):
    import plotly.graph_objects as go
    fig=go.Figure(); cats=rt.groupby('異常內容')['已定位異常次數'].sum().sort_values(ascending=False,kind='stable').index.tolist()
    mx=max(1,float(rt['每百次試塗異常紀錄次數'].max())) if rt['每百次試塗異常紀錄次數'].notna().any() else 1
    for phase,color in zip(phases,['#ce7265','#318b72'] if len(phases)==2 else ['#ce7265','#dfa84e','#318b72']):
        g=rt[rt['改善階段'].eq(phase)].set_index('異常內容').reindex(cats)
        x=g['每百次試塗異常紀錄次數']; labels=[f'{fmt(v)} ({int(k)}/{int(n)})' if pd.notna(v) else '' for v,k,n in zip(x,g['頻率分子'],g['已知總試塗次數'])]
        fig.add_bar(y=cats,x=x,name=phase,orientation='h',marker_color=color,text=labels,textposition='outside',cliponaxis=False,customdata=np.column_stack([g['已定位異常次數'],g['次序待確認紀錄數'],g['頻率分子'],g['已知總試塗次數'],g['已知次數案件數'],g['全部案件數']]),hovertemplate='%{y}<br>每百次試塗異常紀錄：%{x:.2f}<br>分子/分母：%{customdata[2]:.0f}/%{customdata[3]:.0f}<br>全部已定位異常：%{customdata[0]:.0f}次<br>次序待核：%{customdata[1]:.0f}筆<br>已知次數案件/全部案件：%{customdata[4]:.0f}/%{customdata[5]:.0f}<extra>%{fullData.name}</extra>')
    fig.update_layout(barmode='group',meta={'fault_count':True,'fault_frequency':True}); fig.update_xaxes(range=[0,mx*1.6+1],title='每百次試塗異常紀錄次數'); fig.update_yaxes(categoryorder='array',categoryarray=cats[::-1]); return fig


def main_top_compare_figures(rt, phases, typ):
    """Reuse audited layer rates, omit phases without an evaluable denominator."""
    q=rt[rt['異常塗層'].eq('面漆')].copy()
    q=q[q['異常發生率 (%)'].notna()]
    cats=q.groupby('異常內容')['異常案件數'].sum().sort_values(ascending=False,kind='stable').index.tolist()
    out={}
    for i in range(0,len(cats),6):
        part=q[q['異常內容'].isin(cats[i:i+6])]
        suffix=f' ({i//6+1})' if len(cats)>6 else ''
        out[f'{typ}｜面漆異常改善前後比較{suffix}']=fault_compare_fig(part,'面漆',phases,compact=True)
    return out

TOP_COMPARE_NOTE='異常案件紀錄率＝該項面漆異常案件數（事件去重）／面漆可評估案件數；未記錄不代表無異常，無可評估資料不顯示。各階段樣本數及色號組成可能不同，僅呈現觀察差異，非產品不良率或搖變性因果證明。'

def quality_figures_v26(rt, faults, phases, typ):
    out={}
    for layer in LAYERS:
        q=rt[rt['異常塗層'].eq(layer)]
        if q.empty: continue
        cats=q.groupby('異常內容')['異常案件數'].sum().sort_values(ascending=False,kind='stable').index.tolist()
        for i in range(0,len(cats),6):
            part=q[q['異常內容'].isin(cats[i:i+6])]; suffix=f' ({i//6+1})' if len(cats)>6 else ''
            if layer!='面漆' and part['異常發生率 (%)'].notna().any(): out[f'{typ} {layer}異常紀錄率{suffix}']=fault_compare_fig(part,layer,phases)
            out[f'{typ} {layer}異常發生次數{suffix}']=fault_count_fig(part,phases)
    if faults['試塗序次'].notna().any(): out[typ+' 全部異常 Pareto']=fault_pareto_fig(faults)
    return out


def default_phase_windows(lo,hi,mode):
    a=dt.date(2023,11,15); b=dt.date(2024,1,8)
    # Historical boundaries remain stable even when upload contains only a later subset.
    return [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,max(hi,a))] if mode=='兩階段' else [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,b-dt.timedelta(days=1)),(b,max(hi,b))]


def reason_table(d, phases):
    out=[]
    for p in phases:
        g=d[d['改善階段'].eq(p)]; known=g['異常標籤'].fillna('').ne('') | g['首次試塗結果'].eq('OK')
        for r in REASONS:
            count=int(g['異常標籤'].fillna('').str.split(' / ').map(lambda x:r in x).sum()); out.append({'改善階段':p,'異常類別':r,'案件數':count,'可辨識案件數':int(known.sum()),'全部案件數':len(g),'異常發生率 (%)':100*count/known.sum() if known.sum() else np.nan})
    return pd.DataFrame(out)

IMPACT_GROUPS = (
    ('優先改善', '#b74747', '異常較頻繁／停機較長'),
    ('重點關注', '#9a741b', '異常較少／停機較長'),
    ('降低發生率', '#b97826', '異常較頻繁／停機較短'),
    ('持續觀察', '#247961', '異常較少／停機較短'),
)

def impact_thresholds(points):
    """Independent reference limits from finite, paired defect-level observations."""
    a=np.asarray(points,dtype=float).reshape(-1,2)
    a=a[np.isfinite(a).all(axis=1)]
    n=len(a); k=n//10
    if not n: return np.nan,np.nan,'資料不足',n,k
    rates=np.sort(a[:,0])
    xcut=float(rates[k:n-k].mean()) if k else float(np.median(rates))
    return xcut,float(np.median(a[:,1])),('10%截尾平均值（每端）' if k else '中位數（項目少於10）'),n,k


def impact_group(x, y, xmid, ymid):
    # A point on either reference line belongs to the high side.
    return (0 if x >= xmid else 1) if y >= ymid else (2 if x >= xmid else 3)

def impact_order(points, xmid, ymid):
    return sorted(points, key=lambda p:(impact_group(p[0],p[1],xmid,ymid),-p[0],-p[1],p[2]))

def draw_impact_export_labels(fig, ax, points, xmid, ymid):
    """True coordinates, independent robust reference grouping, and a collision-tested numbered key."""
    from matplotlib.transforms import Bbox
    from matplotlib.text import Text
    from collections import defaultdict
    import math, textwrap
    ordered=impact_order(points,xmid,ymid)
    groups=defaultdict(list)
    rows=[]
    for k,(title,color,meaning) in enumerate(IMPACT_GROUPS):
        rows.append(('header',None,title+'｜'+meaning,color))
        members=[(i,x,y,label) for i,(x,y,label) in enumerate(ordered,1) if impact_group(x,y,xmid,ymid)==k]
        if not members: rows.append(('empty',None,'— 無項目','#64748b'))
        for i,x,y,label in members:
            groups[(x,y)].append(i)
            lines=textwrap.wrap(label,width=18,break_long_words=True,break_on_hyphens=False) or ['']
            rows.append(('item',i,f'{i:02d}  '+lines[0],color))
            for line in lines[1:]: rows.append(('cont',i,'      '+line,color))
    fig.set_size_inches(13.5,max(6.0,.235*len(rows)+1.65))
    fig.subplots_adjust(left=.085,right=.64,bottom=.17,top=.88)
    key=fig.add_axes([.675,.17,.315,.71]); key.set_axis_off()
    key.text(0,1.045,'異常項目｜相對改善優先分組',fontsize=12,fontweight='bold',va='bottom',transform=key.transAxes)
    key_text={}
    for j,(kind,i,label,color) in enumerate(rows):
        t=key.text(0,1-(j+.5)/len(rows),label,fontsize=10.5 if kind=='header' else 10, fontweight='bold' if kind=='header' else 'normal',color=color if kind in ('header','item') else '#475569',va='center',transform=key.transAxes)
        if kind=='item': key_text[i]=t
    # Replace the original monochrome scatter, keeping every point's exact coordinates.
    for artist in list(ax.collections): artist.remove()
    for k,(_,color,_) in enumerate(IMPACT_GROUPS):
        subset=[(x,y) for x,y,_ in ordered if impact_group(x,y,xmid,ymid)==k]
        if subset: ax.scatter(*zip(*subset),s=36,color=color,edgecolors='white',linewidths=.5,zorder=4,clip_on=False)
    fig.canvas.draw(); renderer=fig.canvas.get_renderer(); bounds=ax.get_window_extent(renderer)
    occupied=[]
    for x,y in groups:
        px,py=ax.transData.transform((x,y)); occupied.append(Bbox.from_bounds(px-6,py-6,12,12))
    fallback=False
    for (x,y),ids in sorted(groups.items(),key=lambda item:(-item[0][1],item[0][0])):
        color=IMPACT_GROUPS[impact_group(x,y,xmid,ymid)][1]
        text='/'.join(f'{i:02d}' for i in ids)
        ann=ax.annotate(text,(x,y),xytext=(0,10),textcoords='offset points',ha='center',va='center',fontsize=9,fontweight='bold',color=color,zorder=8,bbox=dict(boxstyle='round,pad=.2',fc='white',ec=color,lw=.7),arrowprops=dict(arrowstyle='-',color=color,lw=.65,shrinkA=3,shrinkB=4),annotation_clip=False)
        found=False
        for radius in (12,20,30,42,56,72,92,116,145,180,225,270):
            for angle in (90,0,180,270,45,135,315,225):
                rad=math.radians(angle); ann.set_position((radius*math.cos(rad),radius*math.sin(rad)))
                ann.update_positions(renderer)
                box=Text.get_window_extent(ann,renderer).expanded(1.35,1.55)
                if bounds.contains(box.x0,box.y0) and bounds.contains(box.x1,box.y1) and not any(box.overlaps(b) for b in occupied):
                    occupied.append(box); found=True; break
            if found: break
        if not found:
            ann.remove(); fallback=True
            for i in ids:
                # Keep every item identifiable even when identical coordinates are extremely dense.
                key_text[i].set_text(key_text[i].get_text()+f' [{x:.2f}%, {y:.2f}]')
                key_text[i].set_fontsize(8)
    ax.set_title(ax.get_title(),fontsize=14,pad=12)
    _,_,method,n,k=impact_thresholds([(p[0],p[1]) for p in points])
    fig.text(.085,.055,f'X：{method} {xmid:.2f}%（N={n}，每端截尾{k}項）｜Y：中位數 {ymid:.2f} 分；等於門檻歸高側。',fontsize=10,color='#475569')
    fig.text(.085,.023,'虛線非品質規格；同組依紀錄率、平均停機由高至低排序。停機為案件關聯，非單項異常造成。'+(' 未標號點可依右側座標對照。' if fallback else ''),fontsize=9,color='#475569')


def chart_png(name,fig):
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for font_name in ['Noto Sans CJK TC','Noto Sans CJK JP','Microsoft JhengHei','Arial Unicode MS']:
        if any(f.name==font_name for f in font_manager.fontManager.ttflist): plt.rcParams['font.family']=font_name; break
    plt.rcParams['axes.unicode_minus']=False
    f,ax=plt.subplots(figsize=(8,3.8)); traces=list(fig.data); typ=traces[0].type if traces else ''
    impact_labels=[]
    if (fig.layout.meta or {}).get('management_monthly') and traces:
        meta=fig.layout.meta; bar=traces[0]; xx=np.arange(len(bar.x)); yy=np.asarray(bar.y,dtype=float)
        f.set_size_inches(12,5.6); ax.bar(xx,yy,color=list(bar.marker.color),width=.70)
        from matplotlib.patches import Patch
        ax.legend(handles=[Patch(facecolor=m['color'],label=m['phase']) for m in meta['monthly_means']],loc='upper right',fontsize=8)
        for m in meta['monthly_means']:
            ax.hlines(m['value'],m['start']-.45,m['end']+.45,color=m['color'],linestyle='--',linewidth=1.4,zorder=2)
        for i,v in enumerate(yy):
            if len(xx)<=30:
                m=next((m for m in meta['monthly_means'] if m['start']<=i<=m['end']),None)
                anchor=max(v,m['value']) if m and abs(v-m['value'])<=fig.layout.yaxis.range[1]*.065 else v
                ax.annotate(f'{v:.2f}',(i,anchor),xytext=(0,5),textcoords='offset points',ha='center',va='bottom',fontsize=9,zorder=10,bbox=dict(facecolor='white',edgecolor='none',pad=.5))
        ticks=meta['monthly_ticks']; ax.set_xticks(ticks,[meta['monthly_short'][i] for i in ticks],rotation=45 if len(xx)>12 else 0,ha='right' if len(xx)>12 else 'center',fontsize=10)
        ax.set_ylim(*fig.layout.yaxis.range); ax.set_xlabel('有有效紀錄月份（非等時間距）'); ax.text(.5,1.015,meta['monthly_summary'],transform=ax.transAxes,ha='center',va='bottom',fontsize=10)
    elif (fig.layout.meta or {}).get('pareto_percent') and traces:
        bar,line=traces; xx=np.arange(len(bar.x)); yy=np.asarray(bar.y,dtype=float)
        ax.bar(xx,yy,color=list(bar.marker.color),width=.62,label=bar.name)
        ax.plot(xx,np.asarray(line.y,dtype=float),marker='o',color='#d89038',label=line.name)
        for i,v in enumerate(line.y): ax.annotate(f'{fmt(v)}%',(i,v),xytext=(0,-5 if v>=90 else 5),textcoords='offset points',ha='center',va='top' if v>=90 else 'bottom',fontsize=7,color='#b87525')
        ax.set_xticks(xx,[f'{x}\n{fmt(v)}% ({int(n)}次)' for x,v,n in zip(bar.x,bar.y,bar.customdata)],rotation=40,ha='right',fontsize=8); ax.set_ylim(0,100); ax.set_yticks(np.arange(0,101,20),[f'{v}%' for v in range(0,101,20)]); ax.set_ylabel('異常占比／累積比例 (%)')
    elif typ=='box':
        arrays=[np.asarray(t.y,dtype=float) for t in traces if len(t.y)]; labels=[t.name for t in traces if len(t.y)]; ax.boxplot(arrays,labels=labels,showmeans=True,showfliers=True)
    elif typ=='bar' and getattr(traces[0],'orientation',None)=='h':
        labels=list(traces[0].y); f.set_size_inches(8,max(3.4,len(labels)*.85+1.5)); yy=np.arange(len(labels)); w=.72/max(1,len(traces))
        for j,t in enumerate(traces):
            xx=np.asarray(t.x,dtype=float); pos=yy+(j-(len(traces)-1)/2)*w
            ax.barh(pos,xx,height=w*.9,label=t.name,color=t.marker.color)
            for x,y,txt in zip(xx,pos,t.text):
                if np.isfinite(x): ax.annotate(str(txt),(x,y),xytext=(-4 if x>=72 and not (fig.layout.meta or {}).get('fault_count') else 4,0),textcoords='offset points',va='center',ha='right' if x>=72 and not (fig.layout.meta or {}).get('fault_count') else 'left',fontsize=7,color='white' if x>=72 and not (fig.layout.meta or {}).get('fault_count') else '#203344')
        ax.set_yticks(yy,labels); ax.invert_yaxis(); ax.set_xlim(*(fig.layout.xaxis.range or [0,100]));
        if (fig.layout.meta or {}).get('fault_count'): ax.set_xlabel(str(fig.layout.xaxis.title.text or '異常發生次數'))
        else: ax.set_xticks([0,20,40,60,80,100]); ax.set_xticklabels(['0%','20%','40%','60%','80%','100%']); ax.set_xlabel('異常紀錄率')
    elif typ=='scatter' and all(getattr(t,'mode',None) in ('markers','markers+text') for t in traces):
        is_impact=fig.layout.xaxis.title.text in ('異常案件率 (%)','異常案件紀錄率 (%)')
        for t in traces:
            ax.scatter(t.x,t.y,label=t.name,color=getattr(t.marker,'color',None) or '#547a99',zorder=3)
            for x,y,lab in zip(t.x,t.y,t.text if t.text is not None else ['']*len(t.x)):
                if not lab or not np.isfinite(float(x)) or not np.isfinite(float(y)): continue
                if is_impact: impact_labels.append((float(x),float(y),str(lab)))
                else: ax.annotate(str(lab),(x,y),xytext=(0,7),textcoords='offset points',ha='center',fontsize=7)
        if fig.layout.xaxis.title.text in ('異常案件率 (%)','異常案件紀錄率 (%)'):
            from matplotlib.patches import Rectangle
            from matplotlib.ticker import PercentFormatter
            for shape in fig.layout.shapes or []:
                if shape.type=='rect': ax.add_patch(Rectangle((shape.x0,shape.y0),shape.x1-shape.x0,shape.y1-shape.y0,facecolor=shape.fillcolor,alpha=shape.opacity,linewidth=0,zorder=0))
                elif shape.type=='line':
                    if shape.x0==shape.x1: ax.axvline(shape.x0,color='#8996a3',ls='--',lw=.8)
                    elif shape.y0==shape.y1: ax.axhline(shape.y0,color='#8996a3',ls='--',lw=.8)
            ax.set_xlim(*fig.layout.xaxis.range); ax.set_ylim(*fig.layout.yaxis.range); ax.xaxis.set_major_formatter(PercentFormatter(100)); ax.set_xlabel(str(fig.layout.xaxis.title.text))
        else: ax.axhline(0,color='gray',lw=.8); ax.axvline(0,color='gray',lw=.8)
    else:
        labels=list(fig.layout.xaxis.categoryarray) if fig.layout.xaxis.categoryarray else list(dict.fromkeys(str(x) for t in traces for x in t.x)); loc={x:i for i,x in enumerate(labels)}; bottom=np.zeros(len(labels)); stacked=getattr(fig.layout,'barmode',None)=='stack'
        for j,t in enumerate(traces):
            xx=np.array([loc[str(x)] for x in t.x]); yy=np.array([float(y) if y is not None else np.nan for y in t.y]);
            if t.type=='bar':
                w=.7/max(1,len(traces)); ax.bar(xx if stacked else xx+(j-(len(traces)-1)/2)*w,yy,width=.7 if stacked else w,bottom=bottom[xx] if stacked else None,label=t.name,color=getattr(t.marker,'color',None) or COLORS[j%len(COLORS)]); 
                if t.text is not None:
                    for k,(xv,yv,txt) in enumerate(zip(xx,yy,t.text)):
                        if pd.notna(yv) and (yv>0 or not stacked) and txt not in (None,''):
                            tx=xv if stacked else xv+(j-(len(traces)-1)/2)*w
                            ty=bottom[xv]+yv/2 if stacked else yv
                            ax.annotate(str(txt).replace('<br>','\n'),(tx,ty),xytext=(0,0 if stacked else 3),textcoords='offset points',fontsize=7,ha='center',va='center' if stacked else 'bottom')
                if stacked: bottom[xx]+=np.nan_to_num(yy)
            else:
                target=ax
                if getattr(t,'yaxis',None)=='y2':
                    target=ax.twinx(); target.set_ylim(0,105); target.set_ylabel('%')
                target.plot(xx,yy,marker='D' if getattr(t,'mode',None)=='markers' else 'o',linestyle='None' if getattr(t,'mode',None)=='markers' else ('--' if getattr(t.line,'dash',None)=='dash' else '-'),label=t.name,color=getattr(t.marker,'color',None) or COLORS[j%len(COLORS)])
        if getattr(fig.layout.xaxis,'type',None)=='date':
            tickvals=fig.layout.xaxis.tickvals; ticktext=fig.layout.xaxis.ticktext
            selected=[(loc[str(v)],lab) for v,lab in zip(tickvals,ticktext) if str(v) in loc]
            if selected: ax.set_xticks([v for v,_ in selected]); ax.set_xticklabels([lab for _,lab in selected],rotation=35,ha='right',fontsize=8)
            else: ax.set_xticks(range(len(labels))); ax.set_xticklabels([str(v)[:10] for v in labels],rotation=35,ha='right',fontsize=8)
            times=np.array([pd.Timestamp(v).value for v in labels],dtype=float)
            if len(times)>1:
                for shape in fig.layout.shapes or []:
                    if shape.type=='rect':
                        x0,x1=np.interp([pd.Timestamp(shape.x0).value,pd.Timestamp(shape.x1).value],times,np.arange(len(times)),left=-.5,right=len(times)-.5)
                        ax.axvspan(x0,x1,color=shape.fillcolor,alpha=.07)
            if fig.layout.yaxis.range: ax.set_ylim(*fig.layout.yaxis.range)
        else: ax.set_xticks(range(len(labels))); ax.set_xticklabels([str(x).replace('<br>','\n') for x in (fig.layout.xaxis.ticktext or labels)],rotation=35,ha='right',fontsize=8)
        if fig.layout.yaxis.range: ax.set_ylim(*fig.layout.yaxis.range)
        meta=fig.layout.meta or {}
        for j,(a,b,phase) in enumerate(meta.get('phase_groups',[])):
            color=meta['phase_colors'][phase]; ax.axvspan(a-.5,b+.5,color=color,alpha=.075)
            if j: ax.axvline(a-.5,color='#64748b',ls='--',lw=1)
            ax.text((a+b)/2,1.01,phase,transform=ax.get_xaxis_transform(),ha='center',va='bottom',fontsize=8,color=color)
    ax.set_ylabel(str(fig.layout.yaxis.title.text or '')) if not (typ=='bar' and getattr(traces[0],'orientation',None)=='h') else None; ax.set_title(name,pad=28 if (fig.layout.meta or {}).get('management_monthly') else 22 if (fig.layout.meta or {}).get('phase_groups') else 8); ax.grid(axis='y',alpha=.2); 
    if len(traces)>1 and typ!='box': ax.legend(fontsize=7)
    if impact_labels:
        # Static export: numbered points plus a separately spaced label key. No labels are dropped.
        meta=fig.layout.meta or {}
        xc,yc,_,_,_=impact_thresholds([(p[0],p[1]) for p in impact_labels])
        xmid=float(meta.get('impact_xmid',xc))
        ymid=float(meta.get('impact_ymid',yc))
        draw_impact_export_labels(f,ax,impact_labels,xmid,ymid)
    else:
        f.tight_layout(); reduce_export_label_overlap(f,ax)
    b=io.BytesIO(); f.savefig(b,format='png',dpi=240 if impact_labels or (fig.layout.meta or {}).get('management_monthly') else 180,bbox_inches='tight'); plt.close(f); b.seek(0); return b.getvalue()

def word_bytes_v25(sections, figures, settings, pngs):
    from docx import Document
    from docx.shared import Inches, Pt
    from docx.oxml.ns import qn
    doc=Document(); sec=doc.sections[0]; sec.left_margin=Inches(.65); sec.right_margin=Inches(.65)
    style=doc.styles['Normal']; style.font.name='Arial'; style.font.size=Pt(10); style._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft JhengHei')
    doc.add_heading('43CP PVF塗料品質改善成效追蹤報告',0)
    doc.add_heading('一、分析目的',1); doc.add_paragraph('比較各改善階段之試塗次數、停機時間及面漆、底漆異常紀錄，確認已改善項目及後續待確認問題。')
    doc.add_heading('二、分析期間與資料說明',1); doc.add_paragraph(settings)
    doc.add_paragraph('一般訂單與多PASS訂單分開評估。以事件為單位；合理推定保留證據，停機時間非純試塗時間。異常紀錄率不等同真實不良率；日期分段不代表因果。')
    for title, table, comments, chartnames in sections:
        doc.add_heading(title,1)
        if table is not None and not table.empty: add_word_table(doc,table)
        elif not any(n in figures and figures[n].data for n in chartnames): doc.add_paragraph('無可比較資料。')
        for comment in comments: doc.add_paragraph(str(comment))
        for name in chartnames:
            if name in pngs:
                doc.add_heading(name,2); doc.add_picture(io.BytesIO(pngs[name]),width=Inches(6.5))
            elif name in figures and figures[name].data: doc.add_paragraph(name+'：圖表輸出失敗，請參閱網頁。')
    doc.add_heading('附錄｜指標計算公式',1); add_word_table(doc,METHODS)
    doc.add_paragraph('完整事件、待確認資料、原始紀錄、月別趨勢及逐次異常證據請參閱Excel。')
    out=io.BytesIO(); doc.save(out); return out.getvalue()


def add_word_table(doc,d):
    t=doc.add_table(rows=1,cols=len(d.columns)); t.style='Table Grid'
    for i,c in enumerate(d.columns): t.rows[0].cells[i].text=str(c)
    for r in d.itertuples(index=False,name=None):
        cells=t.add_row().cells
        for i,v in enumerate(r): cells[i].text=fmt(v)



def _scatter_labels(fig, width, height):
    """Place paint-code labels in free pixel rectangles; retain every code in hover."""
    import html
    traces=[t for t in fig.data if t.type=='scatter' and 'text' in (t.mode or '')]
    points=[]
    for t in traces:
        for x,y,lab in zip(t.x,t.y,t.text):
            if pd.notna(x) and pd.notna(y): points.append((float(x),float(y),str(lab)))
    if not points: return 0
    xs,ys,_=zip(*points)
    def bounds(v):
        lo=min(0,min(v)); hi=max(0,max(v)); span=max(hi-lo,1)
        return lo-span*.17,hi+span*.17
    xr,yr=bounds(xs),bounds(ys)
    fig.update_xaxes(range=xr); fig.update_yaxes(range=yr)
    margin=fig.layout.margin; w=width-margin.l-margin.r; h=height-margin.t-margin.b
    def pixel(x,y): return ((x-xr[0])/(xr[1]-xr[0])*w,(y-yr[0])/(yr[1]-yr[0])*h)
    pp=[pixel(x,y) for x,y,_ in points]
    occupied=[(x-8,y-8,x+8,y+8) for x,y in pp]
    def overlaps(a,b): return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    hidden=0
    for (x,y,lab),(px,py) in zip(points,pp):
        tw=max(48,len(lab)*8.5+12); th=23; chosen=None
        for distance in [15,35,60,95,135,185]:
            for dx,dy in [(0,distance),(0,-distance),(tw/2+distance,0),(-tw/2-distance,0),(tw/2+distance,distance),(-tw/2-distance,distance),(tw/2+distance,-distance),(-tw/2-distance,-distance)]:
                a=(px+dx-tw/2,py+dy-th/2,px+dx+tw/2,py+dy+th/2)
                if a[0]>=3 and a[1]>=3 and a[2]<=w-3 and a[3]<=h-3 and not any(overlaps(a,b) for b in occupied):
                    chosen=(dx,dy,a); break
            if chosen: break
        if chosen:
            dx,dy,a=chosen; occupied.append(a)
            fig.add_annotation(x=x,y=y,text=html.escape(lab),showarrow=True,arrowhead=0,arrowwidth=.7,arrowcolor='#82909c',ax=dx,ay=-dy,font=dict(size=13,color='#203344'),bgcolor='rgba(255,255,255,.93)',borderpad=1)
        else: hidden+=1
    for t in traces:
        t.update(mode='markers',hovertemplate=t.hovertemplate or '塗料代碼：%{text}<br>首次合格率變化：%{x:.2f} pp<br>平均停機改善率：%{y:.2f}%<extra></extra>')
    return hidden


def style_chart(name, fig):
    """Compact viewport-fit layout; browser resolves residual label collisions."""
    font='Microsoft JhengHei, Noto Sans CJK TC, PingFang TC, Arial, sans-serif'
    traces=list(fig.data); bars=[t for t in traces if t.type=='bar']
    horizontal=bool(bars and bars[0].orientation=='h')
    pareto=bool((fig.layout.meta or {}).get('pareto_percent'))
    categories=list(dict.fromkeys(str(x) for t in traces for x in (t.x if t.x is not None else []) if isinstance(x,str)))
    ncat=len(categories); nbar=max(1,len(bars)); stack=fig.layout.barmode=='stack'
    grouped_bars=bool(bars and not horizontal and not stack and not pareto)
    phases=(fig.layout.meta or {}).get('phase_groups',[])
    angle=-45 if ncat>10 or max((len(x) for x in categories),default=0)>12 else 0
    top=180 if phases else 125; bottom=155 if angle else 100
    width=1100; height=590; left=75; right=45
    if horizontal:
        height=min(720,max(480,46*len(bars[0].y)+210)); left=205; right=65
    if pareto: bottom=175; angle=-45 if ncat>7 else 0
    if ncat>20 and not horizontal: angle=-60; bottom=150 if not pareto else 190
    # Reserve explicit legend slots: browser CJK font metrics can be zero during iframe initialization.
    legend_names=[str(t.name or '') for t in traces if t.showlegend is not False and t.visible is not False]
    def legend_width(label):
        import unicodedata
        plain=re.sub(r'<[^>]*>','',label)
        return sum(14 if unicodedata.east_asian_width(c) in ('W','F','A') else 8 for c in plain)
    entry=max(115,max((legend_width(n)+56 for n in legend_names),default=115))
    top=145 if phases else 105
    base_top=top
    rows=max(1,(len(legend_names)+max(1,(width-left-right)//entry)-1)//max(1,(width-left-right)//entry))
    top+=28*(rows-1)
    fig.update_layout(title=dict(text=name,font=dict(size=24),x=.02,xanchor='left'),template='plotly_white',colorway=COLORS,autosize=False,width=width,height=height,font=dict(family=font,size=16,color='#203344'),margin=dict(l=left,r=right,t=top,b=bottom),legend=dict(orientation='h',x=0,xanchor='left',y=1.13 if phases else 1.04,yanchor='bottom',font=dict(size=14,family=font),entrywidth=entry,entrywidthmode='pixels',itemsizing='constant',tracegroupgap=8),paper_bgcolor='#fff',plot_bgcolor='#fff',hoverlabel=dict(font=dict(size=15,family=font)),uniformtext=dict(minsize=11,mode='hide'))
    fig.update_xaxes(showline=True,mirror=True,linecolor='#8996a3',linewidth=1,tickfont=dict(size=14),title_font=dict(size=16),automargin=True,tickangle=0 if horizontal else angle)
    fig.update_yaxes(showline=True,linecolor='#8996a3',linewidth=1,tickfont=dict(size=14),title_font=dict(size=16),automargin=True,gridcolor='#e4e9ee',tickangle=0)
    for t in traces:
        if t.type=='bar':
            t.update(textfont=dict(size=13),insidetextanchor='middle',textangle=0,cliponaxis=False)
            if grouped_bars:
                t.update(textposition='outside',outsidetextfont=dict(size=12,color='#203344'),textangle=0)
        elif t.type=='scatter':
            if 'lines' in (t.mode or ''): t.update(line=dict(width=2.5),marker=dict(size=8))
        elif t.type=='box': t.update(line=dict(width=2),marker=dict(size=8,opacity=.7))
    if grouped_bars:
        fig.update_layout(uniformtext=None)
        # Do not rely on Plotly's automatic inside/outside text resizing.
        # Extra vertical headroom accommodates two-line text at the highest bar.
        fig.update_layout(bargap=.26,bargroupgap=.15)
        yr=fig.layout.yaxis.range
        if yr and yr[1] is not None:
            vals=[float(v) for t in bars for v in t.y if pd.notna(v)]
            if vals: fig.update_yaxes(range=[yr[0],max(float(yr[1]),max(vals)*1.22+1)])
    if horizontal:
        fig.update_layout(bargap=.25,bargroupgap=.14)
        for t in bars:
            t.update(textposition=['none' if pd.isna(v) else ('inside' if float(v)>=72 and not (fig.layout.meta or {}).get('fault_count') else 'outside') for v in t.x],textfont=dict(size=13),insidetextfont=dict(size=13,color='white'),outsidetextfont=dict(size=13,color='#203344'))
    if pareto and len(traces)>=2:
        bar,line=traces[:2]
        # Put bar count/share on its own axis-label line. The cumulative labels
        # occupy the plot only; this also resolves the unavoidable first-point collision.
        ticktext=[f'{str(x).replace("－","<br>",1)}<br>{fmt(v)}%（{int(n)}次）' for x,v,n in zip(bar.x,bar.y,bar.customdata)]
        fig.update_xaxes(tickmode='array',tickvals=list(bar.x),ticktext=ticktext,tickangle=angle)
        bar.update(textposition='none')
        line.update(textfont=dict(size=13,color='#a76320'),textposition=['bottom center' if v>=90 else 'top center' for v in line.y])
        fig.update_yaxes(range=[0,100])
    if fig.layout.yaxis.ticksuffix=='%' and fig.layout.yaxis.tickvals:
        fig.update_yaxes(ticktext=[f'{fmt(v)}%' for v in fig.layout.yaxis.tickvals])
    if fig.layout.xaxis.ticksuffix=='%' and fig.layout.xaxis.tickvals:
        fig.update_xaxes(ticktext=[f'{fmt(v)}%' for v in fig.layout.xaxis.tickvals])
    if (fig.layout.meta or {}).get('management_monthly'):
        mm=fig.layout.meta; fig.update_layout(title=dict(text=name+'<br><sup>'+mm['monthly_summary']+'</sup>',font=dict(size=22)),margin=dict(l=75,r=30,t=110,b=110),height=510,bargap=.25)
        fig.update_xaxes(tickangle=-45 if ncat>12 else 0,tickfont=dict(size=12))
        for t in bars:
            t.update(textfont=dict(size=12),outsidetextfont=dict(size=12),textposition='none')
    hidden=0
    if traces and not bars and not (fig.layout.meta or {}).get('impact_priority') and all(t.type=='scatter' and 'lines' not in (t.mode or '') for t in traces):
        hidden=_scatter_labels(fig,width,height)
    meta=dict(fig.layout.meta or {}); meta.update(viewport_fit=True,hidden_scatter_labels=hidden,legend_slot=entry,legend_count=len(legend_names),legend_base_top=base_top); fig.update_layout(meta=meta)
    return fig


def chart_html(fig, name):
    """Fit viewport, then suppress only colliding rendered SVG labels."""
    import html
    config={'toImageButtonOptions':{'format':'png','filename':name,'scale':2},'displaylogo':False,'responsive':True}
    import plotly.graph_objects as go
    export_fig=go.Figure(fig)
    export_fig.update_layout(width=None,autosize=True)
    body=export_fig.to_html(full_html=False,include_plotlyjs=True,config=config,div_id='pvf_chart',default_width='100%')
    script=r"""<script>(function(){
    const gd=document.getElementById('pvf_chart'),host=document.getElementById('pvf_host');
    let queued=false,resizing=false;
    const sel='.barlayer .bartext, .scatterlayer .textpoint text, .infolayer .annotation-text, .xaxislayer-above .xtick text, .yaxislayer-above .ytick text';
    function overlaps(a,b){return a.right+2>b.left&&a.left-2<b.right&&a.bottom+2>b.top&&a.top-2<b.bottom;}
    function resolve(){
      if(!gd._fullLayout)return;
      const nodes=[...gd.querySelectorAll(sel)];
      if(gd._fullLayout.barmode==='group'){
        nodes.filter(e=>e.classList.contains('bartext')&&e.classList.contains('bartext-outside')).forEach(e=>{
          const tf=e.getAttribute('transform')||'';
          e.setAttribute('transform',tf.replace(/scale\([^)]*\)/g,''));
          e.style.fontSize='11px';
        });
      }
      nodes.forEach(e=>{if(e.dataset.pvfBase){e.setAttribute('transform',e.dataset.pvfBase);delete e.dataset.pvfBase;}if(e.dataset.pvfHidden==='1'){e.style.visibility='';delete e.dataset.pvfHidden;}});
      let occupied=[],hidden=0;const frame=host.getBoundingClientRect();
      const keep=e=>{
        if(!e.textContent.trim()||getComputedStyle(e).display==='none'||getComputedStyle(e).visibility==='hidden')return;
        let r=e.getBoundingClientRect();if(!r.width||!r.height)return;
        if(e.classList.contains('bartext-outside')&&gd._fullLayout.barmode==='group'&&!gd.data.some(t=>t.orientation==='h')&&occupied.some(b=>overlaps(r,b))){
          const base=e.getAttribute('transform')||'';
          for(const dy of [12,24,36]){e.setAttribute('transform','translate(0,-'+dy+') '+base);const shifted=e.getBoundingClientRect();if(!occupied.some(b=>overlaps(shifted,b))&&shifted.top>=frame.top+100){e.dataset.pvfBase=base;r=shifted;break;}e.setAttribute('transform',base);}
        }
        if(r.left<frame.left-1||r.right>frame.right+1||occupied.some(b=>overlaps(r,b))){e.style.visibility='hidden';e.dataset.pvfHidden='1';hidden++;}else occupied.push(r);
      };
      nodes.filter(e=>e.classList.contains('annotation-text')).forEach(keep);
      nodes.filter(e=>e.closest('.xtick,.ytick')).forEach(keep);
      nodes.filter(e=>!e.classList.contains('annotation-text')&&!e.closest('.xtick,.ytick')).sort((a,b)=>a.getBoundingClientRect().left-b.getBoundingClientRect().left||a.getBoundingClientRect().top-b.getBoundingClientRect().top).forEach(keep);
      host.dataset.hiddenLabels=String(hidden);
    }
    function schedule(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;resolve();});}
    // Plotly owns responsive sizing. Never relayout/redraw inside ResizeObserver.
    let attempts=0;
    function init(){if(!gd._fullLayout||!gd.on){if(++attempts<100)setTimeout(init,50);return;}gd.on('plotly_afterplot',schedule);schedule();if(document.fonts&&document.fonts.ready)document.fonts.ready.then(schedule);}
    init();})();</script>"""
    return '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>'+html.escape(name)+'</title><style>html,body{margin:0;background:#fff;width:100%;}#pvf_host{width:100%;overflow:hidden;box-sizing:border-box;} .plotly-graph-div{max-width:100%;}</style></head><body><div id="pvf_host">'+body+'</div>'+script+'</body></html>'


def reduce_export_label_overlap(fig, ax):
    """Final renderer check for Word/PNG: move colliding labels or omit them, never alter data."""
    from matplotlib.text import Annotation
    fig.canvas.draw(); renderer=fig.canvas.get_renderer(); occupied=[]
    # Phase headers remain fixed; data labels may move within the plotting area.
    for t in ax.texts:
        if not isinstance(t,Annotation) and t.get_text():
            occupied.append(t.get_window_extent(renderer).expanded(1.05,1.1))
    bounds=ax.get_window_extent(renderer)
    for t in ax.texts:
        if not isinstance(t,Annotation) or not t.get_text(): continue
        original=t.get_position(); isoffset=t.anncoords=='offset points'; found=False
        for dx,dy in [(0,0),(0,10),(0,-10),(12,0),(-12,0),(12,12),(-12,12),(0,23),(0,-23)]:
            if not isoffset and (dx or dy): continue
            t.set_position((original[0]+dx,original[1]+dy))
            box=t.get_window_extent(renderer).expanded(1.04,1.08)
            if box.x0>=bounds.x0-3 and box.x1<=bounds.x1+3 and box.y0>=bounds.y0-4 and box.y1<=bounds.y1+12 and not any(box.overlaps(b) for b in occupied):
                occupied.append(box); found=True; break
        if not found: t.set_visible(False)


def manual_date(text):
    """Strict, unambiguous manual date input; blank is not an error."""
    s=str(text).strip()
    if not s: return None
    if not re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',s):
        raise ValueError('日期格式：YYYY/MM/DD')
    y,m,day=map(int,re.split(r'[-/]',s)); return dt.date(y,m,day)


def trend_intervals(overall, period, phases=(), windows=()):
    """Split calendar periods at exact phase boundaries, never mix phases in one bin."""
    freq={'月':'M','季':'Q','年':'Y','半年':'Q'}[period]
    lo=pd.Timestamp(overall[0]).normalize(); hi=pd.Timestamp(overall[1]).normalize()+pd.Timedelta(days=1)
    ranges=[(p,pd.Timestamp(w[0]).normalize(),pd.Timestamp(w[1]).normalize()+pd.Timedelta(days=1)) for p,w in zip(phases,windows)]
    bins=[]
    for p in pd.period_range(lo,hi-pd.Timedelta(days=1),freq=freq):
        if period=='半年' and p.quarter not in (1,3) and p!=lo.to_period('Q'): continue
        start=pd.Timestamp(p.year,1 if p.quarter<=2 else 7,1) if period=='半年' else p.start_time
        end=start+pd.DateOffset(months=6) if period=='半年' else (p+1).start_time
        a=max(lo,start); b=min(hi,end)
        cuts=sorted({a,b,*[v for _,s,e in ranges for v in (s,e) if a<v<b]})
        base=p.strftime('%Y/%m') if period=='月' else f'{p.year}H{1 if p.quarter<=2 else 2}' if period=='半年' else str(p)
        for s,e in zip(cuts,cuts[1:]):
            phase=next((n for n,l,r in ranges if l<=s<r),'未選期間')
            label=base if len(cuts)==2 else base+' ['+s.strftime('%m/%d')+'–'+(e-pd.Timedelta(days=1)).strftime('%m/%d')+']'
            bins.append(dict(label=label,start=s,end=e,phase=phase))
    return bins


def mark_trend_phases(fig, bins, labels, phases):
    if not phases or not labels: return
    lookup={b['label']:b['phase'] for b in bins}; palette={p:c for p,c in zip(phases,PHASE_COLORS)}; palette['未選期間']='#a1a1aa'
    groups=[]
    for i,label in enumerate(labels):
        phase=lookup[label]
        if groups and groups[-1][2]==phase: groups[-1]=(groups[-1][0],i,phase)
        else: groups.append((i,i,phase))
    for j,(a,b,phase) in enumerate(groups):
        color=palette[phase]
        fig.add_shape(type='rect',xref='x',yref='paper',x0=a-.5,x1=b+.5,y0=0,y1=1,fillcolor=color,opacity=.075,line_width=0,layer='below')
        if j: fig.add_shape(type='line',xref='x',yref='paper',x0=a-.5,x1=a-.5,y0=0,y1=1,line=dict(color='#64748b',dash='dash',width=1.8))
        fig.add_annotation(x=(a+b)/2,y=1.035,xanchor='center',xref='x',yref='paper',text=(chr(65+list(phases).index(phase)) if phase in phases and b-a+1<=2 else phase),hovertext=phase,showarrow=False,font=dict(size=13,color=color),yanchor='bottom')
    fig.update_layout(meta={'phase_groups':groups,'phase_colors':palette})


def trend_figures(d, overall, period, chart_type, phases=(), windows=()):
    """Monthly trend, with exact phase-aware bins and separate missing-count audit."""
    import plotly.graph_objects as go
    bins=trend_intervals(overall,period,phases,windows); labels=[b['label'] for b in bins]
    work=d.copy(); work['期間']=''; work['改善階段']='未選期間'
    for b in bins:
        mask=work[DATE].ge(b['start'])&work[DATE].lt(b['end'])
        work.loc[mask,'期間']=b['label']; work.loc[mask,'改善階段']=b['phase']
    work=work[work['期間'].ne('')]
    monthly=grouped(work,['期間','訂單類型','改善階段'])
    if monthly.empty: return monthly,{}
    monthly['_sort']=monthly['期間'].map({lab:i for i,lab in enumerate(labels)}); monthly=monthly.sort_values(['_sort','訂單類型']).drop(columns='_sort').reset_index(drop=True)
    def series(typ): return monthly[monthly['訂單類型'].eq(typ)].set_index('期間').reindex(labels)
    if chart_type not in set(monthly['訂單類型']): chart_type=monthly['訂單類型'].iloc[0]
    g=series(chart_type); f1=go.Figure(); f2=go.Figure(); f3=go.Figure()
    title='統計月份' if period=='月' else '統計期間'
    def axis(fig,ls,suffix=''):
        fig.update_xaxes(type='category',categoryorder='array',categoryarray=ls,title=title+suffix)
        mark_trend_phases(fig,bins,ls,phases)
    known=g[g['試塗次數確認件數'].fillna(0).gt(0)]; kx=list(known.index)
    for name,color in zip(BUCKETS,['#318b72','#6395c6','#e3ab52','#cf6a60']):
        counts=known[name+'案件數']; pct=known[name+'比例 (%)']; n=known['試塗次數確認件數']
        f1.add_bar(x=kx,y=counts,name=name,marker_color=color,text=[f'{int(c)}件' if c>0 else '' for c in counts],textposition='inside',textangle=0,textfont=dict(color='#203344' if name=='3次' else '#ffffff'),customdata=np.column_stack([pct,n]),hovertemplate='案件數：%{y:.0f}件<br>比例：%{customdata[0]:.2f}%<br>次數已確認案件：%{customdata[1]:.0f}件<extra>%{fullData.name}</extra>')
    f1.update_layout(barmode='stack',bargap=.23); axis(f1,kx,'（有已確認案件）')
    f1.update_yaxes(title='試塗案件數 (件)',rangemode='tozero',dtick=1 if known.empty or known['試塗次數確認件數'].max()<=15 else None)
    if known.empty: f1.add_annotation(text='所選範圍無已確認試塗次數',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    else:
        f1.update_yaxes(range=[0,max(1,float(known['試塗次數確認件數'].max())*1.22)])
        for label,n in zip(kx,known['試塗次數確認件數']): f1.add_annotation(x=label,y=n,text=f'共{int(n)}件',showarrow=False,yshift=13,font=dict(size=13,color='#203344'))
    unknown=g[g['次數未確認案件數'].fillna(0).gt(0)]; ux=list(unknown.index)
    f4=go.Figure(go.Bar(x=ux,y=unknown['次數未確認案件數'],name='次數待確認',marker_color='#9a9da6',text=[f'{int(n)}件' for n in unknown['次數未確認案件數']],textposition='outside',textangle=0,cliponaxis=False,customdata=np.column_stack([unknown['試塗案件數'],unknown['次數未確認比例 (%)']]),hovertemplate='待確認：%{y:.0f}件<br>全部案件：%{customdata[0]:.0f}件<br>待確認比例：%{customdata[1]:.2f}%<extra></extra>'))
    axis(f4,ux,'（有待確認案件）'); f4.update_yaxes(title='待確認案件數 (件)',rangemode='tozero',dtick=1)
    if unknown.empty: f4.add_annotation(text='無待確認試塗次數案件',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    else: f4.update_yaxes(range=[0,max(1.5,float(unknown['次數未確認案件數'].max())*1.25)])
    # Grouped bars show the actual numerator/denominator, including explicit 0%; absent results stay blank.
    types=[(t,c) for t,c in [(NORMAL,'#347cbd'),(MULTI,'#d6923d')] if t in set(monthly['訂單類型'])]
    # Zero first-pass yield is a valid observation, not missing data.
    valid_series={}
    for typ,color in types:
        a=series(typ)
        valid_series[typ]=a.loc[a['首次結果確認件數'].fillna(0).gt(0) & a[RATES[0]].notna()]
    rx=[lab for lab in labels if any(lab in a.index for a in valid_series.values())]
    for typ,color in types:
        a=valid_series[typ].reindex(rx).dropna(subset=[RATES[0]])
        if a.empty: continue
        y=a[RATES[0]]; n=a['首次結果確認件數']; ok=(y*n/100).round()
        text=[f'{fmt(v)}%<br>({int(k)}/{int(q)})' for v,k,q in zip(y,ok,n)]
        f2.add_bar(x=list(a.index),y=y,name=typ,marker_color=color,text=text,textposition='outside',textangle=0,cliponaxis=False,insidetextanchor='middle',textfont=dict(size=11),customdata=np.column_stack([ok,n]),hovertemplate='首次合格率：%{y:.2f}%<br>首次OK：%{customdata[0]:.0f}件<br>首次結果確認件數：%{customdata[1]:.0f}件<extra>%{fullData.name}</extra>')
    f2.update_layout(barmode='group',bargap=.25,bargroupgap=.08,uniformtext_minsize=10,uniformtext_mode='hide'); axis(f2,rx,'（有有效首次結果）'); f2.update_yaxes(range=[0,112],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='首次試塗合格率')
    if not rx: f2.add_annotation(text='無有效首次試塗結果',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    timed=g[g['有效停機紀錄件數'].fillna(0).gt(0)]; tx=list(timed.index)
    for col,color in zip(TIME,['#347cbd','#31917b','#c66b4d']):
        f3.add_bar(x=tx,y=timed[col],name=col,marker_color=color,text=timed[col].map(fmt),textposition='outside',textangle=0,cliponaxis=False,customdata=timed['有效停機紀錄件數'],hovertemplate='%{y:.2f} min<br>有效停機紀錄件數：%{customdata:.0f}<extra>%{fullData.name}</extra>')
    f3.update_layout(barmode='group',bargap=.25,bargroupgap=.08); axis(f3,tx,'（有有效停機紀錄）'); f3.update_yaxes(title='停機時間 (min)',rangemode='tozero')
    if tx:
        f3.update_yaxes(range=[0,max(1,float(timed[TIME[-1]].max())*1.22)])
        f3.update_xaxes(tickmode='array',tickvals=tx,ticktext=[f'{x}<br>({int(n)}件)' for x,n in zip(tx,timed['有效停機紀錄件數'])])
    else: f3.add_annotation(text='無有效停機紀錄',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    return monthly,{chart_type+' 試塗次數分布趨勢':f1,'首次試塗合格率期間比較':f2,chart_type+' 試塗停機時間期間比較':f3,chart_type+' 試塗次數待確認案件趨勢':f4}


def choose_source_sheet(b):
    """Select the largest worksheet with the required source headers; no cross-sheet duplication."""
    with pd.ExcelFile(io.BytesIO(b)) as book:
        compatible=[]
        for i,name in enumerate(book.sheet_names):
            header=book.parse(name,nrows=0)
            if not set(REQUIRED).issubset({norm(c) for c in header.columns}):
                continue
            # Read a single required column to measure actual data rows, not formatted empty rows.
            line=book.parse(name,usecols=lambda c:norm(c)=='線別')
            n43=int(line.iloc[:,0].map(norm).str.upper().eq('43CP').sum())
            compatible.append((n43,len(line),name.casefold()=='sheet1',-i,name))
        if not compatible:
            raise ValueError('找不到包含必要欄位的原始資料工作表：'+', '.join(REQUIRED))
        return max(compatible)[-1]


# V25: one calculation source for management dashboard and exports.
PHASE_COLORS=['#64748b','#d69a3d','#27876c']
METHODS=pd.DataFrame([
 ('跨PASS連續試塗','同訂單同面漆、同日時間連續且有明示後續PASS或連續試塗序次，跨PASS不另建事件；原始試塗序次與事件內次數分開；已結束後另行試塗分開計算。'),
 ('試塗次數判定','以實際試塗序次、獨立量測及結果為依據；同次正背面/N側S側不重複計次，交接及預定再試不計次；找不到可連結後續紀錄則以已知實際紀錄結算，歸屬不明仍待確認。'),
 ('試塗次數分布','各次數案件數／次數已確認或合理推定案件數；未知另列。'),
 ('重複試塗率','已知至少兩次案件數／可判定是否重複試塗案件數。'),
 ('首次合格率','首次OK／首次結果可判定件數；特採及特採待確認非OK。'),
 ('最終合格率','最終OK／最終OK、NG、特採案件數。'),
 ('退料率','明示及推定退料／可判定退料或可投產案件數。'),
 ('停機時間','有效事件停機分鐘數之平均、中位數及最大值；總和除60為小時。非純試塗時間。'),
 ('塗層異常紀錄率','該層該類異常之不重複案件數／具有該塗層評估證據之案件數。涵蓋全部試塗次序；未記載異常不代表實際無異常。'),
 ('塗層評估證據','明示層別異常、可辨識塗料代碼及實際品質評估紀錄，或明示層別膜厚量測；僅有塗料名稱、未確認之層別不列入。多層共用結果不視為各層獨立合格。'),
 ('已定位異常發生次數','同事件、同試塗次序、同層、同具體異常去重；次序未知及未能比對最終摘要另外列為待核紀錄，不當作已知發生次數。'),
 ('每百次試塗異常紀錄次數','分子＝可定位且次序不超過該事件已知總試塗次數之異常次數；分母＝同訂單類型同階段已知總試塗次數（含合理推定、人工確認）；×100。未知總次數事件與未定位異常不納入此指標，但保留於絕對次數及待核紀錄。所有層別共用整體試塗量，不是各層別真實不良率。'),
 ('因果及處置','僅擷取原文導致／造成等關係；同段處置供追溯，不推論原料根因。'),
 ('無法確認塗層及製程','無可靠塗層評估分母，不計層別案件紀錄率；仍列次數、每百次試塗異常紀錄次數及待核紀錄。'),
 ('Pareto','已知試塗次序之同事件、同次序、同層、同類異常去重；各類次數／總次數，累積至100%。'),
 ('改善判定','變化率=(後-前)/前×100%；前期0不計相對變化。比例採雙側Fisher精確檢定（p≤0.05），Newcombe-Wilson 95%差值區間；10個百分點為暫定實務門檻。時間採Mann–Whitney U分布檢定及4000次Bootstrap平均/中位數差值區間，最大值僅描述。每百次頻率僅描述（同事件內試塗非獨立）。多項比較未校正，結果為探索性，不能證明因果。'),
 ('比較限制','日期分段不是因果證據；一般／多PASS分開，仍需核對各PASS、色號及資料完整度。空白不視為0。'),
],columns=['指標','計算及判定方式'])

def quality_evidence(events, links, faults, old_assess):
    """Use exposure with actual assessment evidence, not only positive cases.
    Rates are documentation rates, never true defect probabilities.
    """
    rows=[]
    for _,e in events.iterrows():
        eid=e['事件編號']; src=links[links['事件編號'].eq(eid)]
        if '計入試塗停機' in src: src=src[src['計入試塗停機'].fillna(False)]
        found=set(faults.loc[faults['事件編號'].eq(eid),'異常塗層'])
        old=set(old_assess.loc[old_assess['事件編號'].eq(eid)&old_assess['可判定'],'異常塗層'])
        declarations=set(); assessed=set(); unresolved=False
        for t in src[REMARK]:
            layers,uncertain=explicit_material_scope(t)
            unresolved|=uncertain
            declarations.update(layers)
            # Explicit declaration plus observed result/check, not a material mention alone.
            check=bool(re.search(r'確認.{0,45}(?:色差|膜厚|光澤|表面品質)|(?:色差|膜厚|光澤|表面品質).{0,12}(?:OK|NG|合格|不符)|(?:總膜厚|膜厚)\s*[:：]?\s*\d|(?:E|ΔE)\s*[:：]\s*-?\d|試塗(?:最終)?結果\s*[:：]?\s*(?:OK|NG)',t,re.I))
            if check and len(layers)==1 and not uncertain: assessed.update(layers)
            # A numeric measured layer thickness is direct evidence of a layer check,
            # even if its material code was not written. Do not infer a fault or paint code.
            for lm in LAYER_RE.finditer(t):
                lay=layer_name(lm.group())
                if lay in LAYERS[:4] and re.match(r'\s*(?:膜厚)\s*[:：]?\s*\d+(?:\.\d+)?\s*(?:um|μm|µm)',t[lm.end():],re.I):
                    # Explicit layer measurement, not a bare material specification (e.g. 面漆:CODE(20um)).
                    assessed.add(lay)
        # A single unambiguous declared layer plus a documented event outcome also establishes evaluation scope.
        if len(declarations)==1 and not unresolved and e.get('最終試塗結果') in ('OK','NG','特採','特採待確認'): assessed.update(declarations)
        for layer in LAYERS:
            reasons=[]
            if layer in found: reasons.append('明示或推定層別異常')
            if layer in assessed: reasons.append('塗層／塗料代碼及品質評估或層別量測')
            if layer in old and layer not in found: reasons.append('既有單次合格／層別評估證據')
            rows.append({'事件編號':eid,'異常塗層':layer,'可判定':bool(reasons),'評估依據':'；'.join(reasons),'有記錄異常':layer in found,'有塗層宣告':layer in declarations})
    return pd.DataFrame(rows,columns=['事件編號','異常塗層','可判定','評估依據','有記錄異常','有塗層宣告'])

def relative_change(a,b):
    if pd.isna(a) or pd.isna(b): return np.nan
    if a==0: return 0. if b==0 else np.nan
    return 100*(b-a)/a

def change_text(a,b):
    if pd.isna(a) or pd.isna(b): return '—'
    if a==0 and b!=0: return '由0新增（不適用%）'
    return f'{relative_change(a,b):+.2f}%'

def verdict(a,b,na,nb,better='down'):
    if pd.isna(a) or pd.isna(b) or not na or not nb: return '資料不足，無法判定'
    delta=(b-a)*(1 if better=='up' else -1)
    return ('觀察值持平' if abs(delta)<1e-9 else '觀察改善方向，尚待驗證' if delta>0 else '觀察不利方向，尚待驗證')+('；樣本少' if min(na,nb)<5 else '')

def wilson(k,n):
    z=1.959963984540054; p=k/n; den=1+z*z/n
    mid=(p+z*z/(2*n))/den; half=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return max(0.,mid-half),min(1.,mid+half)

def proportion_test(a,b,na,nb,better='down'):
    if pd.isna(a) or pd.isna(b) or not na or not nb: return '資料不足，無法判定',np.nan,np.nan,np.nan
    na,nb=int(na),int(nb); ka,kb=round(a*na/100),round(b*nb/100)
    pa,pb=ka/na,kb/nb; la,ua=wilson(ka,na); lb,ub=wilson(kb,nb)
    diff=pb-pa; lo=diff-np.hypot(pb-lb,ua-pa); hi=diff+np.hypot(ub-pb,pa-la)
    try:
        from scipy.stats import fisher_exact
        pv=float(fisher_exact([[ka,na-ka],[kb,nb-kb]],alternative='two-sided').pvalue)
    except ImportError:
        from math import comb
        total=ka+kb; den=comb(na+nb,na)
        weights=[comb(total,j)*comb(na+nb-total,na-j) for j in range(max(0,na-(na+nb-total)),min(na,total)+1)]
        obs=comb(total,ka)*comb(na+nb-total,na-ka)
        pv=min(1.,sum(w for w in weights if w<=obs)/den)
    favorable=100*diff*(1 if better=='up' else -1)
    if pv<=.05:
        status=('改善差異明確' if favorable>0 else '不利差異明確')+('；實務幅度較小' if abs(favorable)<10 else '')
    elif abs(favorable)>=10: status='呈改善趨勢，尚待驗證' if favorable>0 else '呈不利趨勢，尚待驗證'
    else: status='差異不明確'
    if min(na,nb)<5: status+='；樣本少'
    return status,pv,100*lo,100*hi

def duration_test(g,p,q,key):
    x=g.loc[g['改善階段'].eq(p),MIN].dropna().to_numpy(float); y=g.loc[g['改善階段'].eq(q),MIN].dropna().to_numpy(float)
    if not len(x) or not len(y): return '資料不足，無法判定',np.nan,np.nan,np.nan
    if key==TIME[2]: return '極值僅供參考（受樣本數影響）',np.nan,np.nan,np.nan
    stat=np.mean if key==TIME[0] else np.median
    if min(len(x),len(y))<2: return '樣本不足，僅供觀察',np.nan,np.nan,np.nan
    rng=np.random.default_rng(310); n=4000
    dx=stat(x[rng.integers(len(x),size=(n,len(x)))],axis=1); dy=stat(y[rng.integers(len(y),size=(n,len(y)))],axis=1)
    lo,hi=np.quantile(dy-dx,[.025,.975])
    try:
        from scipy.stats import mannwhitneyu
        pv=float(mannwhitneyu(x,y,alternative='two-sided').pvalue)
    except ImportError:
        pv=np.nan
    delta=stat(y)-stat(x)
    status=('縮短趨勢，尚待驗證' if delta<0 else '延長趨勢，尚待驗證' if delta>0 else '觀察值持平')
    if lo>0 or hi<0: status='縮短（Bootstrap區間未跨0）' if hi<0 else '延長（Bootstrap區間未跨0）'
    if min(len(x),len(y))<5: status+='；樣本少'
    if pd.isna(pv): status+='；未安裝SciPy，無MW檢定'
    return status,pv,float(lo),float(hi)

def efficiency_test(g,p,q,key,a,b,na,nb,better):
    return duration_test(g,p,q,key) if key in TIME else proportion_test(a,b,na,nb,better)

def rate_text(v,n,k=None):
    if pd.isna(v) or not n: return '—'
    k=round(v*n/100) if k is None else k
    return f'{fmt(v)}% ({int(k)}/{int(n)})'

def phase_metrics(g,phases):
    return {p:metrics(g[g['改善階段'].eq(p)]) for p in phases}

def efficiency_table(g,phases):
    vals=phase_metrics(g,phases); rows=[]
    for p in phases:
        c=g.loc[g['改善階段'].eq(p),'試塗次數'].dropna(); vals[p]['已知試塗總次數']=c.sum() if len(c) else np.nan
    specs=[('訂單數','訂單數',None,None),('試塗案件數','試塗案件數',None,None),('次數待確認','次數未確認案件數',None,None),('已知試塗總次數','已知試塗總次數',None,None)]
    specs += [(b+'案件比例',b+'比例 (%)','試塗次數確認件數',None) for b in BUCKETS]
    specs += [('重複試塗率',RATES[1],'重複試塗確認件數','down'),('首次試塗合格率',RATES[0],'首次結果確認件數','up'),('最終合格率','試塗最終合格率 (%)','最終結果確認件數','up'),('退料率','試塗退料率 (%)','退料判定確認件數','down'),('總停機時間 (hr)','總停機時間 (hr)',None,None)]
    specs += [(k,k,'有效停機紀錄件數','down') for k in TIME]
    for title,key,den,direction in specs:
        row={'評估項目':title}; israte=key in RATES or key in ['試塗最終合格率 (%)','試塗退料率 (%)'] or key.endswith('比例 (%)')
        for p,m in vals.items():
            v=m[key]; n=m[den] if den else 0
            row[p]=rate_text(v,n) if israte else (fmt(v)+(f' ({n}件)' if den and pd.notna(v) else '') if m['試塗案件數'] else '—')
        a,b=vals[phases[0]],vals[phases[-1]]
        if direction:
            av,bv=a[key],b[key]; diff=bv-av
            row['首末變化率 (%)']=change_text(av,bv)
            row['首末評估']=efficiency_test(g,phases[0],phases[-1],key,av,bv,a[den],b[den],direction)[0]
        else: row.update({'首末變化率 (%)':'—','首末評估':'—'})
        rows.append(row)
    return pd.DataFrame(rows)

def efficiency_findings(g,phases,typ):
    vals=phase_metrics(g,phases); rows=[]
    for name,key,den,better in [('重複試塗率',RATES[1],'重複試塗確認件數','down'),('首次合格率',RATES[0],'首次結果確認件數','up'),('最終合格率','試塗最終合格率 (%)','最終結果確認件數','up'),('退料率','試塗退料率 (%)','退料判定確認件數','down'),('平均停機時間',TIME[0],'有效停機紀錄件數','down'),('停機時間中位數',TIME[1],'有效停機紀錄件數','down'),('最長停機時間',TIME[2],'有效停機紀錄件數','down')]:
        for i,j in ([(0,1),(1,2),(0,2)] if len(phases)==3 else [(0,1)]):
            p,q=phases[i],phases[j]; a,b=vals[p],vals[q]; va,vb=a[key],b[key]; na,nb=a[den],b[den]; status,pv,lo,hi=efficiency_test(g,p,q,key,va,vb,na,nb,better)
            show=lambda v,n: rate_text(v,n) if key not in TIME else ('—' if pd.isna(v) else f'{fmt(v)}分鐘 ({n}件)')
            rows.append({'訂單類型':typ,'評估項目':name,'比較階段':p+' → '+q,'前期':show(va,na),'後期':show(vb,nb),'變化率 (%)':change_text(va,vb),'p-value':pv,'差值95%CI下限':lo,'差值95%CI上限':hi,'檢定方法':'Mann–Whitney U（分布）；Bootstrap差值區間（分鐘）' if key in TIME and key!=TIME[2] else '極值描述' if key in TIME else 'Fisher exact；Newcombe-Wilson差值區間（百分點）','初步判定':status,'說明':f'{name}：{show(va,na)} → {show(vb,nb)}，{status}。'})
    return pd.DataFrame(rows)

def efficiency_figs(g,phases,typ):
    import plotly.graph_objects as go
    m=phase_metrics(g,phases); out={}
    specs=[('平均試塗次數','次/件',lambda h,a:h['試塗次數'].mean(),'試塗次數確認件數'),('首次試塗合格率','%',lambda h,a:a[RATES[0]],'首次結果確認件數'),('平均停機時間','分/件',lambda h,a:a[TIME[0]],'有效停機紀錄件數'),('最長停機時間','分',lambda h,a:a[TIME[2]],'有效停機紀錄件數')]
    for label,unit,calc,den in specs:
        f=go.Figure(); values=[]; xp=[]; colors=[]; ns=[]
        for p,color in zip(phases,PHASE_COLORS):
            a=m[p]; n=a[den]; v=calc(g[g['改善階段'].eq(p)],a)
            if n and pd.notna(v):
                values.append(v); xp.append(p); colors.append(color); ns.append(n)
        if values:
            f.add_bar(x=xp,y=values,marker_color=colors,text=[f'{v:.2f}'+('%' if unit=='%' else '')+f'<br>({n}件)' for v,n in zip(values,ns)],textposition='outside',customdata=ns,hovertemplate='%{y:.2f} '+unit+'<br>有效件數 %{customdata}<extra></extra>')
            f.update_layout(showlegend=False); f.update_yaxes(title=unit,range=[0, max(1,max(values)*1.35)] if unit!='%' else [0,120],ticksuffix='%' if unit=='%' else None)
            out[typ+'｜'+label]=f
    f=go.Figure()
    for b,color in zip(BUCKETS,['#318b72','#6395c6','#e3ab52','#cf6a60']):
        ps=[p for p in phases if m[p]['試塗次數確認件數']]; y=[m[p][b+'比例 (%)'] for p in ps]
        if ps: f.add_bar(name=b,x=ps,y=y,marker_color=color,text=[f'{v:.2f}%' if v>=8 else '' for v in y],textposition='inside',customdata=[m[p][b+'案件數'] for p in ps],hovertemplate='%{y:.2f}%（%{customdata}件）<extra>%{fullData.name}</extra>')
    if f.data:
        f.update_layout(barmode='stack'); f.update_yaxes(title='試塗案件比例',range=[0,100],ticksuffix='%'); out[typ+'｜試塗次數分布']=f
    return out


def management_trends(g,overall,phases,windows,typ):
    """Compact observed-month bars; exact phase boundaries and event-weighted means."""
    import plotly.graph_objects as go
    bins=[b for b in trend_intervals(overall,'月',phases,windows) if b['phase'] in phases]
    palette=dict(zip(phases,PHASE_COLORS)); out={}
    for col,label,unit in [('試塗次數','月別平均試塗次數','次/件'),(MIN,'月別平均停機時間','分/件')]:
        records=[]
        for b in bins:
            x=g.loc[g[DATE].ge(b['start'])&g[DATE].lt(b['end'])&g['改善階段'].eq(b['phase']),col].dropna()
            if len(x): records.append((b,float(x.mean()),len(x)))
        if not records: continue
        labels=[b['label'] for b,v,n in records]; vals=[v for b,v,n in records]
        # Keep split months distinct even when both segments have observations.
        short=[b['start'].strftime('%y/%m')+(f"-{b['start'].day:02d}" if '[' in b['label'] else '') for b,v,n in records]
        means=[]; f=go.Figure()
        for phase in phases:
            ix=[i for i,(b,v,n) in enumerate(records) if b['phase']==phase]
            if not ix: continue
            h=g.loc[g['改善階段'].eq(phase)&g[DATE].ge(pd.Timestamp(overall[0]))&g[DATE].lt(pd.Timestamp(overall[1])+pd.Timedelta(days=1)),col].dropna()
            if len(h): means.append(dict(phase=phase,start=min(ix),end=max(ix),value=float(h.mean()),n=len(h),color=palette[phase]))
        f.add_bar(x=labels,y=vals,marker_color=[palette[b['phase']] for b,v,n in records],showlegend=False,text=[f'{v:.2f}' for v in vals],textposition='outside',customdata=[[n,b['phase'],b['start'].strftime('%Y/%m/%d'),(b['end']-pd.Timedelta(days=1)).strftime('%Y/%m/%d')] for b,v,n in records],hovertemplate='%{customdata[2]} – %{customdata[3]}<br>%{customdata[1]}<br>平均 %{y:.2f} '+unit+'<br>有效 %{customdata[0]}件<extra></extra>')
        step=max(1,int(np.ceil(len(labels)/24)))
        ticks=sorted(set(range(0,len(labels),step))|{len(labels)-1}|{m['start'] for m in means})
        f.update_xaxes(type='category',categoryorder='array',categoryarray=labels,tickmode='array',tickvals=[labels[i] for i in ticks],ticktext=[short[i] for i in ticks],title='有有效紀錄月份（非等時間距）')
        f.update_yaxes(title=unit,range=[0,max(1,max(vals)*1.28)])
        for m in means:
            f.add_shape(type='line',xref='x',yref='y',x0=m['start']-.45,x1=m['end']+.45,y0=m['value'],y1=m['value'],line=dict(color=m['color'],dash='dash',width=1.5),layer='below')
        # Foreground labels: lift near the phase mean and mask any reference-line intersection.
        f.update_traces(textposition='none')
        if len(labels)<=30:
            for i,v in enumerate(vals):
                m=next((m for m in means if m['start']<=i<=m['end']),None)
                anchor=max(v,m['value']) if m and abs(v-m['value'])<=max(1,max(vals)*1.28)*.065 else v
                f.add_annotation(x=labels[i],y=anchor,text=f'{v:.2f}',showarrow=False,yanchor='bottom',yshift=5,font=dict(size=12,color='#203344'),bgcolor='white',borderpad=1)
        # A compact subtitle gives exact phase averages without labels competing with bars.
        summary='　｜　'.join(f"{m['phase']} 平均 {m['value']:.2f} (N={m['n']})" for m in means)
        f.update_layout(bargap=.25,meta=dict(management_monthly=True,monthly_short=short,monthly_ticks=ticks,monthly_means=means,monthly_summary=summary))
        out[typ+'｜'+label]=f
    return out


def layer_management_fig(g,assess,phases,typ):
    import plotly.graph_objects as go
    f=go.Figure()
    for p,color in zip(phases,PHASE_COLORS):
        ids=set(g.loc[g['改善階段'].eq(p),'事件編號']); a=assess[assess['事件編號'].isin(ids)]; y=[]; labels=[]; counts=[]
        for layer in ['面漆','底漆','背底漆','背面漆']:
            h=a[a['異常塗層'].eq(layer)]; valid=set(h.loc[h['可判定'],'事件編號']); bad=set(h.loc[h['有記錄異常'],'事件編號']); valid|=bad
            y.append(100*len(bad)/len(valid) if valid else None); counts.append(len(valid)); labels.append(f'{y[-1]:.2f}%<br>({len(bad)}/{len(valid)})' if valid else '')
        if any(counts): f.add_bar(name=p,x=['面漆','底漆','背底漆','背面漆'],y=y,text=labels,marker_color=color,textposition='outside')
    f.update_layout(barmode='group'); f.update_yaxes(title='異常案件紀錄率',ticksuffix='%',range=[0,120]); return f


def report_chart_note(name,fig,r=None):
    suffix=name.split('｜')[-1]
    metric={'平均試塗次數':'平均試塗次數','首次試塗合格率':'首次合格率 (%)','平均停機時間':'平均停機 (分/件)','最長停機時間':'最長停機 (分)'}
    if r and suffix in metric:
        q=r['diag']['各階段差值']; q=q[q['指標'].eq(metric[suffix])].tail(1)
        if not q.empty:
            a=q.iloc[0]; unit=' 個百分點' if suffix=='首次試塗合格率' else ''
            if np.isfinite([a['前期'],a['後期']]).all(): return f"{a['前期']:.2f} → {a['後期']:.2f}（N={a['前期N']}/{a['後期N']}）；差值 {a['差值']:+.2f}{unit}。"+('最大值受樣本數影響，僅供參考。' if suffix=='最長停機時間' else '觀察差異，非因果證明。')
    if '月別' in suffix: return '虛線為各階段有效案件加權平均；僅顯示有紀錄月份，非等時間距。'
    if 'Pareto' in suffix: return '依已定位且去重之異常次數計算，非異常案件率；累計占比上限100%。'
    if '停機時間分析' in suffix: return '停機時間為案件關聯，非單項異常造成；虛線僅供相對分組，非品質規格。'
    if '試塗次數分布' in suffix: return '試塗1次不等於首次合格；各比例以次數有效案件為分母。'
    if '異常' in suffix: return '異常紀錄率以可評估案件為分母，未記錄不代表合格；無有效資料不當作0。'
    return '依有效紀錄比較；日期分段為觀察性結果，非因果證明。'


def management_ppt(settings,figs,pngs,diagnostics=None,include_trends=False):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
    slide=prs.slides.add_slide(prs.slide_layouts[0]); slide.shapes.title.text='43CP PVF 塗料品質改善成效'; slide.placeholders[1].text=settings+'\n目標：降低試塗次數、停機時間及品質異常，辨識後續改善重點。'
    def table_slide(title,frame,note=''):
        if frame is None or frame.empty: return
        for start in range(0,len(frame),8):
            sub=frame.iloc[start:start+8]; sl=prs.slides.add_slide(prs.slide_layouts[6]); tf=sl.shapes.add_textbox(Inches(.45),Inches(.2),Inches(12.4),Inches(.6)).text_frame; tf.text=title; tf.paragraphs[0].font.size=Pt(24)
            tbl=sl.shapes.add_table(len(sub)+1,len(sub.columns),Inches(.45),Inches(1.05),Inches(12.4),Inches(min(5.6,.55*(len(sub)+1)))).table
            for i,c in enumerate(sub.columns): tbl.cell(0,i).text=str(c)
            for j,row in enumerate(sub.itertuples(index=False,name=None),1):
                for i,v in enumerate(row): tbl.cell(j,i).text=fmt(v)
            for row in tbl.rows:
                for cell in row.cells:
                    cell.text_frame.word_wrap=True
                    for par in cell.text_frame.paragraphs: par.font.name='Microsoft JhengHei'; par.font.size=Pt(14 if len(sub.columns)<=5 else 11)
            foot=sl.shapes.add_textbox(Inches(.45),Inches(6.7),Inches(12.4),Inches(.65)).text_frame; foot.text=note; foot.paragraphs[0].font.size=Pt(11)
    for typ,r in (diagnostics or {}).items():
        table_slide(typ+'｜各階段改善總覽',r['diag']['各階段改善總覽'],'N為各指標有效案件數；前後差異為觀察結果。')
        table_slide(typ+'｜Topcoat / Primer coat 逐次異常改善前後',r['tq']['塗層逐次比較'],TRIAL_NOTE)
    for name,fig in figs.items():
        if name not in pngs or (not include_trends and '月別' in name): continue
        if (fig.layout.meta or {}).get('impact_priority') and len(fig.data) and np.unique(np.asarray(fig.data[0].x,dtype=float)).size<=1:
            typ=name.split('｜')[0]; r=(diagnostics or {}).get(typ,{})
            frame=r.get('new',{}).get('tables',{}).get('異常營運衝擊',pd.DataFrame())
            if not frame.empty:
                table_slide(name,frame[['異常項目','異常案件數','面漆可評估案件數','異常案件率 (%)','平均停機(分)','停機有效件數']],'有效點的紀錄率相同，X軸無區分能力；以實際件數及停機時間供核對。')
                continue
        sl=prs.slides.add_slide(prs.slide_layouts[6]); box=sl.shapes.add_textbox(Inches(.4),Inches(.2),Inches(12.5),Inches(.65)); par=box.text_frame.paragraphs[0]; par.text=name; par.font.name='Microsoft JhengHei'; par.font.size=Pt(24); par.font.color.rgb=RGBColor(32,51,68)
        from PIL import Image
        img=pngs[name]; w,h=Image.open(io.BytesIO(img)).size; scale=min(12.4/w,5.7/h); sl.shapes.add_picture(io.BytesIO(img), Inches((13.333-w*scale)/2), Inches(.9), width=Inches(w*scale),height=Inches(h*scale))
        foot=sl.shapes.add_textbox(Inches(.5), Inches(6.8), Inches(12.3), Inches(.6)); pp=foot.text_frame.paragraphs[0]; pp.text=report_chart_note(name,fig,(diagnostics or {}).get(name.split('｜')[0])); pp.font.name='Microsoft JhengHei'; pp.font.size=Pt(12)
    for typ,r in (diagnostics or {}).items():
        for label in ['每次試塗關聯停機','停機差值拆解','共同色號等權摘要']:
            frame=r['diag'][label]
            if label=='共同色號等權摘要':
                if frame.empty: frame=pd.DataFrame([{'判讀':'無共同色號／同PASS有效比較資料，暫不評估'}])
                else:
                    frame=frame.drop(columns=['小樣本組數'])
                note='各共同組等權平均；完整逐色號與樣本數明細請參閱Excel。非因果證明。'
            elif label=='每次試塗關聯停機':
                frame=frame[['改善階段','有效案件數','次數/件','停機/次(分)','停機/件(分)']]
                note='同時具有效試塗次數及停機時間之案件；停機含等待與調整。'
            else: note='停機差值＝次數變化關聯＋每次時間變化關聯；非因果證明。'
            table_slide(typ+'｜'+label,frame,note)
        table_slide(typ+'｜後續改善方向',r['actions'],'待確認方向，非已證實根因。')
    summary=[]
    for typ,r in (diagnostics or {}).items():
        q=r['diag']['各階段差值']; pair=q['比較階段'].iloc[-1] if not q.empty else ''
        # Select first-to-last by the final pair in the ordered comparisons.
        for key in ['平均試塗次數','首次合格率 (%)','平均停機 (分/件)','面漆異常紀錄率 (%)','底漆異常紀錄率 (%)']:
            a=q[q['指標'].eq(key)]; a=a.tail(1)
            if not a.empty:
                v=a.iloc[0]; summary.append({'訂單類型':typ,'指標':key,'前期':fmt(v['前期'])+' / N='+str(v['前期N']),'後期':fmt(v['後期'])+' / N='+str(v['後期N']),'變化':fmt(v['差值'])})
    if summary: table_slide('整體改善成效｜首末階段',pd.DataFrame(summary),'比例差值為百分點；其餘為原單位。前後樣本量及色號組成不同，僅供觀察。')
    b=io.BytesIO(); prs.save(b); return b.getvalue()


def quality_verdict(a,b):
    status=proportion_test(a['異常發生率 (%)'],b['異常發生率 (%)'],a['可判定案件數'],b['可判定案件數'])[0]
    status=status.replace('改善差異明確','紀錄率下降差異明確').replace('不利差異明確','紀錄率上升差異明確')
    if a['全部案件數'] and b['全部案件數'] and a['可判定案件數'] and b['可判定案件數']:
        ca=a['可判定案件數']/a['全部案件數']; cb=b['可判定案件數']/b['全部案件數']
        if abs(ca-cb)>=.2: status+='；評估涵蓋率差異大'
    return status

def quality_summary_v25(g,faults,assess,phases):
    summary,rt=task5_summary(g,faults,assess,phases); rows=[]
    for _,r in summary.iterrows():
        sub=rt[rt['異常塗層'].eq(r['異常塗層'])&rt['異常內容'].eq(r['異常項目'])].set_index('改善階段'); row=r.to_dict()
        a,b=sub.loc[phases[0]],sub.loc[phases[-1]]
        row['改善判定']=quality_verdict(a,b)
        row['頻率判定']=verdict(a['每百次試塗異常紀錄次數'],b['每百次試塗異常紀錄次數'],a['已知次數案件數'],b['已知次數案件數']).replace('觀察改善方向，尚待驗證','紀錄頻率下降（僅描述）').replace('觀察不利方向，尚待驗證','紀錄頻率上升（僅描述）')
        rows.append(row)
    out=pd.DataFrame(rows,columns=[*summary.columns,'改善判定','頻率判定']); return out,rt

def quality_findings(rt,phases,typ):
    rows=[]
    for (layer,cat),g in rt.groupby(['異常塗層','異常內容']):
        a=g.set_index('改善階段')
        for i,j in ([(0,1),(1,2),(0,2)] if len(phases)==3 else [(0,1)]):
            p,q=phases[i],phases[j]; x,y=a.loc[p],a.loc[q]; vx,vy=x['異常發生率 (%)'],y['異常發生率 (%)']; nx,ny=x['可判定案件數'],y['可判定案件數']; status=quality_verdict(x,y)
            fx,fy=x['每百次試塗異常紀錄次數'],y['每百次試塗異常紀錄次數']; fs=verdict(fx,fy,x['已知次數案件數'],y['已知次數案件數']).replace('觀察改善方向，尚待驗證','紀錄頻率下降（僅描述）').replace('觀察不利方向，尚待驗證','紀錄頻率上升（僅描述）')
            if x['全部案件數'] and y['全部案件數'] and abs(x['已知次數案件數']/x['全部案件數']-y['已知次數案件數']/y['全部案件數'])>=.2: fs+='；已知次數涵蓋率差異大'
            freq_note=f'每百次紀錄頻率：{fmt(fx)} → {fmt(fy)}，{fs}。'
            xx=rate_text(vx,nx,x['異常案件數'])+f'｜{int(x["已定位異常次數"])}次；待核{int(x["次序待確認紀錄數"])}筆'; yy=rate_text(vy,ny,y['異常案件數'])+f'｜{int(y["已定位異常次數"])}次；待核{int(y["次序待確認紀錄數"])}筆'
            rows.append({'訂單類型':typ,'塗層':layer,'異常項目':cat,'比較階段':p+' → '+q,'前期':xx,'後期':yy,'變化率 (%)':change_text(vx,vy),'p-value':proportion_test(vx,vy,nx,ny)[1],'每百次頻率前期':fx,'每百次頻率後期':fy,'每百次頻率判定':fs,'初步判定':status,'說明':f'{layer}{cat}：{xx} → {yy}，{status}。'})
    return pd.DataFrame(rows,columns=['訂單類型','塗層','異常項目','比較階段','前期','後期','變化率 (%)','p-value','每百次頻率前期','每百次頻率後期','每百次頻率判定','初步判定','說明'])

def layer_coverage(g,assess,phases):
    rows=[]
    for layer in LAYERS[:4]:
        for p in phases:
            ids=set(g.loc[g['改善階段'].eq(p),'事件編號']); a=assess[assess['事件編號'].isin(ids)&assess['異常塗層'].eq(layer)]
            known=int(a['可判定'].sum()); rows.append({'塗層':layer,'改善階段':p,'全部案件數':len(ids),'層別可評估案件數':known,'其他或未明案件數':len(ids)-known,'有記錄異常案件數':int(a['有記錄異常'].sum())})
    return pd.DataFrame(rows)

TOP_NOTE='僅納入單一面漆代碼且具有面漆評估證據的案件；層別未明、製程及其他塗層不歸入面漆。平均異常數＝有效已定位異常次數／試塗次數已知之可評估案件數（次／件）；未定位或超出人工確認次數的紀錄另列。異常案件率為有異常紀錄案件／可評估案件，非實際不良率。日期分段僅反映改善前後觀察差異，非搖變性因果證明。'

def top_fault_group(category):
    if category.startswith(('膜厚','黏度')) or category in ('流動性不佳','塗膜不均','輥痕','流掛','橘皮','流平不良'):
        return '流變性可能相關（非根因）'
    if category in SURFACE_DEFECTS or category==SURFACE_UNKNOWN: return '表面品質異常'
    return '其他品質異常'

def top_coating_analysis(g,faults,assess,phases,links=None):
    # Use effective (manually corrected) event code. Never allocate a multi-code event to each code.
    base=g[['事件編號','面漆代碼','訂單類型','PASS類別','改善階段','試塗次數',DATE,'訂單號碼','塗料批號']].copy()
    base['面漆代碼']=base['面漆代碼'].map(norm)
    base['單一面漆']=base['面漆代碼'].map(lambda x: bool(x and len(x.split(' / '))==1 and valid_material_code(x)))
    assessed=set(assess.loc[assess['異常塗層'].eq('面漆')&assess['可判定'],'事件編號'])
    base['面漆可評估']=base['事件編號'].isin(assessed)&base['單一面漆']
    base['試塗次數已知']=pd.to_numeric(base['試塗次數'],errors='coerce').gt(0)
    base['納入平均異常數']=base['面漆可評估']&base['試塗次數已知']
    base['排除原因']=np.select([~base['單一面漆'],~base['面漆可評估'],~base['試塗次數已知']],['面漆代碼未明或多代碼','缺面漆評估證據','試塗次數未確認（僅案件率）'],default='')
    ff=faults.loc[faults['異常塗層'].eq('面漆')].drop(columns=['塗料代碼'],errors='ignore').merge(base,on='事件編號',how='inner',suffixes=('','_事件'))
    ff['有效定位']=ff['納入平均異常數']&pd.to_numeric(ff['試塗序次'],errors='coerce').ge(1)&pd.to_numeric(ff['試塗序次'],errors='coerce').le(pd.to_numeric(ff['試塗次數'],errors='coerce'))
    ff['異常分類']=ff['異常內容'].map(top_fault_group)
    # A negative for a specific defect requires explicit evidence, not merely another defect or a generic OK.
    negatives={}
    if links is not None:
        for _,e in base[base['單一面漆'] & base['試塗次數'].eq(1)].iterrows():
            eid=e['事件編號']; src=links[links['事件編號'].eq(eid)]
            if '計入試塗停機' in src: src=src[src['計入試塗停機'].fillna(False)]
            original=g[g['事件編號'].eq(eid)].iloc[0]; materials=layer_materials(original,src)
            for t in src[REMARK]:
                if single_trial_layer(t,materials,src)!='面漆': continue
                for cat in FAULTS:
                    # Explicit absence of a named defect; do not infer absence from a generic surface check.
                    if re.search(r'(?:無|未見|未發現|未出現|沒有)\s*(?:明顯)?\s*'+re.escape(cat)+r'(?=$|[，,。；;\s/、])',t): negatives.setdefault(cat,set()).add(eid)
                    family=next((x for x in ('膜厚','色差','光澤','黏度') if cat.startswith(x)),None)
                    if family and re.search(family+r'\s*[:：]?\s*(?:OK|合格|正常|符合規格)(?=$|[，,。；;\s/、])',t,re.I): negatives.setdefault(cat,set()).add(eid)
    rows=[]; sums=[]
    for code,cg in base[base['單一面漆']].groupby('面漆代碼',sort=True):
        cf=ff[ff['面漆代碼'].eq(code)&ff['面漆可評估']]
        categories=sorted(cf['異常內容'].unique())
        for p in phases:
            b=cg[cg['改善階段'].eq(p)]; f=cf[cf['改善階段'].eq(p)]
            n=len(b); a=int(b['面漆可評估'].sum()); k=int(b['納入平均異常數'].sum())
            def stats(h,cat=None):
                loc=h[h['有效定位']].drop_duplicates(['事件編號','試塗序次','異常內容'])
                count=len(loc); bad=h['事件編號'].nunique(); pending=int((~h['有效定位']).sum())
                # Broad layer evidence supports recorded-case rate only; item-specific evidence is separate.
                ids=set(b['事件編號']); positive=set(h['事件編號'])
                specific=len(positive | (ids & negatives.get(cat,set()))) if cat else a
                # If any unresolved occurrence exists, do not present a point estimate of complete counts.
                return {'試塗案件數':n,'可評估案件數':a,'平均有效案件數':k,'異常案件數':bad,'已定位異常次數':count,'待核異常紀錄數':pending,'異常案件率 (%)':100*bad/specific if specific else np.nan,'平均異常數 (次/件)':count/k if k and not pending else np.nan,'項目可評估案件數':specific,'項目待確認案件數':n-specific,'全案件異常紀錄率 (%)':100*bad/n if n else np.nan,'平均已定位異常數下限 (次/件)':count/k if k else np.nan}
            sums.append({'面漆代碼':code,'改善階段':p,**stats(f)})
            for cat in categories:
                rows.append({'面漆代碼':code,'異常分類':top_fault_group(cat),'異常項目':cat,'改善階段':p,**stats(f[f['異常內容'].eq(cat)],cat)})
    statcols=['試塗案件數','可評估案件數','平均有效案件數','異常案件數','已定位異常次數','待核異常紀錄數','異常案件率 (%)','平均異常數 (次/件)','項目可評估案件數','項目待確認案件數','全案件異常紀錄率 (%)','平均已定位異常數下限 (次/件)']
    long=pd.DataFrame(rows,columns=['面漆代碼','異常分類','異常項目','改善階段',*statcols]); summary=pd.DataFrame(sums,columns=['面漆代碼','改善階段',*statcols])
    def wide(data,keys):
        out=[]
        for key,grp in data.groupby(keys,sort=True):
            if not isinstance(key,tuple): key=(key,)
            r=dict(zip(keys,key)); indexed=grp.set_index('改善階段')
            for p in phases:
                for c in statcols: r[p+'｜'+c]=indexed.at[p,c]
            p,q=phases[0],phases[-1]; x=indexed.at[p,'異常案件率 (%)']; y=indexed.at[q,'異常案件率 (%)']
            na,nb=[int(indexed.at[z,'項目可評估案件數']) for z in (p,q)]
            total_a,total_b=[int(indexed.at[z,'試塗案件數']) for z in (p,q)]
            pending=int(indexed.at[p,'待核異常紀錄數']+indexed.at[q,'待核異常紀錄數'])
            change=(x-y)/x*100 if pd.notna(x) and pd.notna(y) and x>0 else np.nan
            pv=lo=hi=np.nan
            if not na or not nb: status='資料不足'
            elif na!=total_a or nb!=total_b: status='評估不完整，僅描述'
            elif min(na,nb)<5: status='樣本少，僅供參考'
            else:
                status,pv,lo,hi=proportion_test(x,y,na,nb,'down')
            if pd.notna(x) and pd.notna(y) and x==0 and y>0: direction='後期新增異常紀錄'
            elif pd.isna(x) or pd.isna(y): direction='無法比較'
            elif x>y: direction='下降'
            elif x<y: direction='上升'
            else: direction='持平'
            r.update({'首末改善幅度 (%)':change,'比較判定':status,'紀錄變化':direction,'Fisher p值':pv,'差值95%CI下限 (百分點)':lo,'差值95%CI上限 (百分點)':hi,'資料提醒':('含待核次序；' if pending else '')+'觀察性比較，非因果'})
            out.append(r)
        return pd.DataFrame(out,columns=[*keys,*[p+'｜'+c for p in phases for c in statcols],'首末改善幅度 (%)','比較判定','紀錄變化','Fisher p值','差值95%CI下限 (百分點)','差值95%CI上限 (百分點)','資料提醒'])
    detail=wide(long,['面漆代碼','異常分類','異常項目']); summary_w=wide(summary,['面漆代碼'])
    for frame in (detail,summary_w):
        for c in ['面漆分母比較判定','面漆分母Fisher p值','面漆分母差值CI下限','面漆分母差值CI上限']: frame[c]=pd.Series(index=frame.index,dtype=object if c=='面漆分母比較判定' else float)
        for p in phases:
            frame[p+'｜面漆案件紀錄率 (%)']=100*frame[p+'｜異常案件數']/frame[p+'｜可評估案件數'].replace(0,np.nan)
        p,q=phases[0],phases[-1]
        for i,r in frame.iterrows():
            x,y=[r[z+'｜面漆案件紀錄率 (%)'] for z in (p,q)]; na,nb=[r[z+'｜可評估案件數'] for z in (p,q)]
            status,pv,lo,hi=proportion_test(x,y,na,nb)
            frame.loc[i,['面漆分母比較判定','面漆分母Fisher p值','面漆分母差值CI下限','面漆分母差值CI上限']]=[status,pv,lo,hi]
    return dict(summary=summary_w,detail=detail,long=long,phase_summary=summary,audit=base,trace=ff)

def top_count_table(detail,phases,summary=None):
    out=detail[['面漆代碼','異常項目']].copy()
    for p in phases:
        n=detail[p+'｜試塗案件數']; out[p+'｜已定位次數']=detail[p+'｜已定位異常次數'].where(n.gt(0)); out[p+'｜待核紀錄']=detail[p+'｜待核異常紀錄數'].where(n.gt(0)); out[p+'｜案件數']=n
    if summary is not None:
        extra=[]
        for _,r in summary[~summary['面漆代碼'].isin(out['面漆代碼'])].iterrows():
            item={'面漆代碼':r['面漆代碼'],'異常項目':'無面漆異常紀錄（非合格證明）'}
            for p in phases:
                n=r[p+'｜試塗案件數']; item.update({p+'｜已定位次數':0 if n else np.nan,p+'｜待核紀錄':0 if n else np.nan,p+'｜案件數':n})
            extra.append(item)
        if extra: out=pd.concat([out,pd.DataFrame(extra)],ignore_index=True)
    return out.sort_values(['面漆代碼','異常項目']).reset_index(drop=True)

TOP_COUNT_NOTE='單位：次；— 表示該期間無試塗案件；0 表示無已定位異常紀錄。待核紀錄另列於完整統計，不代表合格。'

def top_compact_table(detail, phases, windows, summary=None, events=None, show_rates=False):
    """Presentation only: preserve numeric counts and missing values from the audit table."""
    full=top_count_table(detail,phases,summary)
    cols=['面漆代碼','異常項目']+[p+'｜已定位次數' for p in phases]
    out=full[cols].copy()
    out.columns=['面漆代碼','異常項目']+[f'{p}\n{pd.Timestamp(w[0]):%Y/%m/%d} ～ {pd.Timestamp(w[1]):%Y/%m/%d}' for p,w in zip(phases,windows)]
    if show_rates:
        out=out.astype(object)
        idx=detail.set_index(['面漆代碼','異常項目'])
        for i,row in out.iterrows():
            key=(row['面漆代碼'],row['異常項目'])
            for j,p in enumerate(phases):
                v=row.iloc[j+2]; rate=idx.loc[key,p+'｜面漆案件紀錄率 (%)'] if key in idx.index else np.nan
                out.iloc[i,j+2]=f'{fmt(v)}（{fmt(rate)}%）' if pd.notna(rate) else fmt(v)
    if events is not None:
        out.columns=list(out.columns[:2])+[f'{c}\n共 {len(events[events["改善階段"].eq(p)])} 件｜{fmt(events.loc[events["改善階段"].eq(p),"試塗次數"].sum(min_count=1))} 次已知試塗' for c,p in zip(out.columns[2:],phases)]
    return out

def top_compact_html(table, title='', standalone=False):
    import html
    esc=lambda v: html.escape(str(v),quote=True)
    parts=['<div class="pvf-compact"><table style="width:100%;table-layout:fixed;border-collapse:collapse;font-size:14px;line-height:1.45;color:inherit">']
    if title: parts.append('<caption style="text-align:left;font-weight:600;padding:8px 0">'+esc(title)+'</caption>')
    widths=[18,28]+[54/max(1,len(table.columns)-2)]*(len(table.columns)-2)
    parts.append('<colgroup>'+''.join(f'<col style="width:{w}%">' for w in widths)+'</colgroup><thead><tr>')
    for i,c in enumerate(table.columns):
        pieces=str(c).split('\n')
        label=esc(pieces[0])+('<div style="font-size:11px;font-weight:400;white-space:normal;margin-top:4px">'+'</div><div style="font-size:11px;font-weight:400">'.join(esc(x) for x in pieces[1:])+'</div>' if len(pieces)>1 else '')
        parts.append(f'<th style="border:1px solid #b6bec8;padding:10px 5px;background:rgba(100,116,139,.10);text-align:{"left" if i<2 else "center"};overflow-wrap:anywhere">{label}</th>')
    parts.append('</tr></thead><tbody>')
    for j,(_,group) in enumerate(table.groupby('面漆代碼',sort=False,dropna=False)):
        for k,row in enumerate(group.itertuples(index=False,name=None)):
            parts.append('<tr style="background:'+('rgba(100,116,139,.045)' if j%2 else 'transparent')+'">')
            if k==0: parts.append(f'<td rowspan="{len(group)}" style="border:1px solid #b6bec8;padding:8px 6px;vertical-align:top;font-weight:600;overflow-wrap:anywhere">{esc(row[0])}</td>')
            for i,v in enumerate(row[1:]):
                parts.append(f'<td style="border:1px solid #b6bec8;padding:7px 6px;text-align:{"left" if i==0 else "center"};overflow-wrap:anywhere">{esc(fmt(v))}</td>')
            parts.append('</tr>')
    parts.append('</tbody></table><p style="font-size:12px;margin:8px 0">'+esc(TOP_COUNT_NOTE)+'</p></div>')
    body=''.join(parts)
    return ('<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+'</title></head><body style="font-family:Arial,sans-serif;margin:20px">'+body+'</body></html>') if standalone else body


def paired_top_detail(ta,phases):
    detail=ta['detail'].copy(); summary=ta['summary']; p,q=phases[0],phases[-1]
    summary=summary[(summary[p+'｜試塗案件數']>0)&(summary[q+'｜試塗案件數']>0)]
    detail=detail[detail['面漆代碼'].isin(summary['面漆代碼'])].copy()
    return detail

def top_rate_figs(summary,phases,typ):
    import plotly.graph_objects as go
    out={}
    for metric,title in [('全案件異常紀錄率 (%)','各面漆色號異常案件紀錄率'),('平均異常數 (次/件)','各面漆色號平均已定位異常數')]:
        f=go.Figure()
        for phase,color in zip(phases,COLORS):
            vals=summary[phase+'｜'+metric]; f.add_bar(name=phase,x=summary['面漆代碼'],y=vals,text=vals.map(fmt),marker_color=color,customdata=summary[phase+'｜試塗案件數'],hovertemplate='%{x}<br>%{y:.2f}<br>全部案件數 %{customdata}<extra>%{fullData.name}</extra>')
        f.update_layout(barmode='group',yaxis_title=metric)
        if metric.endswith('(%)'): f.update_yaxes(range=[0,100])
        out[typ+'｜'+title]=f
    return out

BATCH_MAIN_COLS=['面漆代碼','本次面漆批號','異常內容','異常次數','異常案件','已確認批號試塗次數']
def repeated_batch_view(frame):
    return frame.loc[frame['重複異常'].eq('是'),BATCH_MAIN_COLS].copy()

TREND_MAIN_COLS=['期間','改善階段','面漆可評估案件','異常案件','案件發生率 (%)','首試有效案件','首試異常案件','首試異常率 (%)']
IMPACT_NOTE='異常案件率＝該異常去重案件／當期面漆可評估案件×100%；虛線：X為當期有效異常項目案件率的每端10%截尾平均值（每端截尾數向下取整；不足10項改採中位數），Y為各項平均停機時間的中位數；截尾僅用於計算門檻，不刪除圖中資料，僅供相對優先分組，等於門檻歸高側；依優先改善、重點關注、降低發生率、持續觀察排列，同組依案件率及平均停機由高至低排序，非品質規格。停機及退料為案件關聯，非單項異常造成之時間或因果；不可跨項目加總。未記錄不等於合格。'
TASK3_NOTE='案件發生率為面漆異常紀錄案件／面漆可評估案件；首試異常率為首試有該類紀錄案件／面漆可評估且首次結果已知案件。未記錄不等於合格；分群非根因判定。'
METHODS=pd.concat([METHODS,pd.DataFrame([('Task 3 指標',TASK3_NOTE),('改善優先分組',IMPACT_NOTE)],columns=METHODS.columns)],ignore_index=True)
GROUPS3=['膜厚與流變相關','表面外觀缺陷','色差與光澤','物性／塗料／設備']
def mechanism3(cat):
    if cat.startswith(('膜厚','黏度')) or cat=='流動性不佳': return GROUPS3[0]
    if cat.startswith(('色差','光澤')): return GROUPS3[2]
    if cat in SURFACE_DEFECTS or cat==SURFACE_UNKNOWN: return GROUPS3[1]
    return GROUPS3[3]
def ratio3(k,n): return 100*k/n if n else np.nan
def task3_scope(g,faults,assess):
    ids=set(assess.loc[assess['異常塗層'].eq('面漆')&assess['可判定'],'事件編號'])
    b=g[g['事件編號'].isin(ids)].copy()
    f=faults[faults['異常塗層'].eq('面漆')&faults['事件編號'].isin(b['事件編號'])].copy()
    f=f.merge(b[['事件編號','試塗次數']],on='事件編號',how='left')
    f['定位']=f['試塗序次'].ge(1)&f['試塗序次'].le(f['試塗次數']); f['機制']=f['異常內容'].map(mechanism3)
    return b,f
def mechanism_rows(g,faults,assess):
    b,f=task3_scope(g,faults,assess); known=b[b['試塗次數'].gt(0)]; first=b[b['首次試塗結果'].isin(['OK','NG'])]; rows=[]
    for cat in GROUPS3:
        h=f[f['機制'].eq(cat)]; loc=h[h['定位']]; k=len(loc.drop_duplicates(['事件編號','試塗序次','異常內容'])); n=len(b); m=known['試塗次數'].sum(); first_k=h[h['試塗序次'].eq(1)&h['事件編號'].isin(first['事件編號'])]['事件編號'].nunique()
        rows.append({'異常分群':cat,'全部案件':len(g),'面漆可評估案件':n,'異常案件':h['事件編號'].nunique(),'案件發生率 (%)':ratio3(h['事件編號'].nunique(),n),'已定位次數':k,'待核紀錄':int((~h['定位']).sum()),'已知試塗次數':m,'每百次頻率':ratio3(k,m),'首試有效案件':len(first),'首試異常案件':first_k,'首試異常率 (%)':ratio3(first_k,len(first))})
    return pd.DataFrame(rows)
def task3_trend(g,faults,assess,overall,phases,windows,unit):
    # Numerical audit only: no Task 3 trend figure is built or exported.
    bins=trend_intervals(overall,unit,phases,windows); rows=[]
    for b in bins:
        if b['phase'] not in phases: continue
        h=g[g[DATE].ge(b['start'])&g[DATE].lt(b['end'])]; r=mechanism_rows(h,faults,assess).iloc[0].to_dict(); rows.append({'期間':b['label'],'改善階段':b['phase'],**r})
    return pd.DataFrame(rows)
def task3_new(g,faults,assess,ledger,phases,windows,overall,typ,full_audit=True):
    import plotly.graph_objects as go
    b,f=task3_scope(g,faults,assess)
    mech=pd.concat([mechanism_rows(g[g['改善階段'].eq(p)],faults,assess).assign(改善階段=p) for p in phases],ignore_index=True) if full_audit else pd.DataFrame()
    figs={}
    # Current phase prioritization; each event counted once per defect.
    cur=g[g['改善階段'].eq(phases[-1])]; cb,cf=task3_scope(cur,faults,assess); rows=[]; total=int(cf['定位'].sum())
    for cat,h in cf.groupby('異常內容'):
        e=cur[cur['事件編號'].isin(h['事件編號'])]; k=int(h['定位'].sum()); counts=e['試塗次數'].dropna(); dur=e[MIN].dropna(); rows.append({'異常項目':cat,'異常案件數':len(e),'已定位次數':k,'待核紀錄':int((~h['定位']).sum()),'Pareto占比 (%)':ratio3(k,total),'異常案件率 (%)':ratio3(len(e),len(cb)),'面漆可評估案件數':len(cb),'≥3次有效件數':len(counts),'≥3次案件率 (%)':ratio3(int(counts.ge(3).sum()),len(counts)),'平均停機(分)':dur.mean(),'停機有效件數':len(dur),'退料件數':int(e['生產判定'].isin(['退料','推定退料']).sum())})
    impact=pd.DataFrame(rows,columns=['異常項目','異常案件數','已定位次數','待核紀錄','Pareto占比 (%)','異常案件率 (%)','面漆可評估案件數','≥3次有效件數','≥3次案件率 (%)','平均停機(分)','停機有效件數','退料件數']).sort_values('已定位次數',ascending=False); impact['累計占比 (%)']=impact['Pareto占比 (%)'].cumsum().clip(upper=100); impact=impact.sort_values(['異常案件率 (%)','平均停機(分)'],ascending=False)
    pareto_faults=cf.loc[cf['定位']].drop_duplicates(['事件編號','試塗序次','異常塗層','異常內容'])
    if not pareto_faults.empty: figs[typ+'｜面漆異常 Pareto']=fault_pareto_fig(pareto_faults)
    plot=impact.dropna(subset=['異常案件率 (%)','平均停機(分)'])
    if not plot.empty:
        # Current-phase descriptive limits, not quality specifications.
        xmid,ymid,xmethod,n,k=impact_thresholds(plot[['異常案件率 (%)','平均停機(分)']].to_numpy())
        xmax=min(100,max(5,float(plot['異常案件率 (%)'].max())*1.28)); ymax=max(10,float(plot['平均停機(分)'].max())*1.28)
        fig=go.Figure(go.Scatter(x=plot['異常案件率 (%)'],y=plot['平均停機(分)'],text=plot['異常項目'],mode='markers+text',textposition='top center',customdata=plot[['異常案件數','面漆可評估案件數','停機有效件數','退料件數']],hovertemplate='%{text}<br>異常案件紀錄率：%{x:.2f}%（%{customdata[0]}/%{customdata[1]}件）<br>平均停機：%{y:.2f} 分（有效 %{customdata[2]} 件）<br>退料／推定退料：%{customdata[3]} 件<extra></extra>',marker=dict(size=9,color='#547a99')))
        for x0,x1,y0,y1,color in [(0,xmid,0,ymid,IMPACT_GROUPS[3][1]),(xmid,xmax,0,ymid,IMPACT_GROUPS[2][1]),(0,xmid,ymid,ymax,IMPACT_GROUPS[1][1]),(xmid,xmax,ymid,ymax,IMPACT_GROUPS[0][1])]:
            fig.add_shape(type='rect',x0=x0,x1=x1,y0=y0,y1=y1,fillcolor=color,opacity=.09,line_width=0,layer='below')
        fig.data[0].marker.color=[IMPACT_GROUPS[impact_group(float(x),float(y),xmid,ymid)][1] for x,y in zip(plot['異常案件率 (%)'],plot['平均停機(分)'])]
        fig.add_vline(x=xmid,line_dash='dash',line_color='#8996a3'); fig.add_hline(y=ymid,line_dash='dash',line_color='#8996a3')
        fig.update_layout(xaxis_title='異常案件紀錄率 (%)',yaxis_title='平均停機時間 (分)',showlegend=False,meta=dict(impact_priority=True,impact_xmid=xmid,impact_ymid=ymid,impact_xmethod=xmethod,impact_n=n,impact_trim_k=k))
        fig.update_xaxes(range=[0,xmax],ticksuffix='%'); fig.update_yaxes(range=[0,ymax]); figs[typ+'｜異常項目與停機時間分析']=fig

    xc,yc,xmethod,n,k=impact_thresholds(plot[['異常案件率 (%)','平均停機(分)']].to_numpy())
    impact['X分界 (%)']=xc; impact['Y分界 (分)']=yc; impact['X分界方法']=xmethod; impact['有效異常項目數']=n; impact['每端截尾項目數']=k
    impact['改善優先分組']=[IMPACT_GROUPS[impact_group(x,y,xc,yc)][0] if np.isfinite([x,y,xc,yc]).all() else '資料不足' for x,y in zip(impact['異常案件率 (%)'],impact['平均停機(分)'])]

    j=f.merge(ledger[['事件編號','試塗序次','面漆代碼','本次面漆批號','納入批號統計']],on=['事件編號','試塗序次'],how='left'); valid=j['定位']&j['納入批號統計'].eq(True); good=j[valid]; batch=good.groupby(['面漆代碼','本次面漆批號','異常內容']).agg(異常次數=('事件編號','size'),異常案件=('事件編號','nunique')).reset_index().sort_values('異常次數',ascending=False)
    exposure=ledger[ledger['事件編號'].isin(g['事件編號'])&ledger['納入批號統計'].eq(True)].groupby(['面漆代碼','本次面漆批號']).agg(已確認批號試塗次數=('事件編號','size')).reset_index()
    batch=batch.merge(exposure,on=['面漆代碼','本次面漆批號'],how='left'); batch['重複異常']=np.where(batch['異常次數']>=2,'是','否')
    trend=task3_trend(g,faults,assess,overall,phases,windows,'季') if full_audit else pd.DataFrame()
    half=task3_trend(g,faults,assess,overall,phases,windows,'半年') if full_audit else pd.DataFrame()
    return {'tables':{'面漆機制比較':mech,'異常營運衝擊':impact,'季度趨勢':trend,'半年趨勢':half,'面漆批號異常追蹤':batch,'批號待核':j[~valid]},'figs':figs}

def top_management(ta,phases):
    out=[]; p,q=phases[0],phases[-1]
    for _,r in ta['summary'].iterrows():
        d=ta['detail'][ta['detail']['面漆代碼'].eq(r['面漆代碼'])]; a=d[p+'｜全案件異常紀錄率 (%)']; b=d[q+'｜全案件異常紀錄率 (%)']; valid=a.notna()&b.notna()
        out.append({'面漆代碼':r['面漆代碼'],'紀錄率下降項目':'、'.join(d.loc[valid&(a>b),'異常項目']),'後期仍有異常':'、'.join(d.loc[d[q+'｜異常案件數'].gt(0),'異常項目']),'紀錄率上升項目':'、'.join(d.loc[valid&(a<b),'異常項目']),'改善評估':r['比較判定'] if valid.any() else '資料不足','前期案件數':r[p+'｜試塗案件數'],'後期案件數':r[q+'｜試塗案件數']})
    return pd.DataFrame(out,columns=['面漆代碼','紀錄率下降項目','後期仍有異常','紀錄率上升項目','改善評估','前期案件數','後期案件數'])

TOP_NOTE='僅單一面漆代碼；全案件異常紀錄率＝有該異常紀錄案件／全部該色號案件，非實際不良率。項目可評估率僅使用明確異常或單次試塗明確合格／無該缺陷證據；未記載不視為合格。平均異常數為已定位次數／有效案件，含待核次序時不顯示完整平均值；下限另列。比較僅反映日期分段觀察差異，非搖變性因果證明。'
METHODS=pd.concat([METHODS,pd.DataFrame([('面漆色號改善分析',TOP_NOTE),('首末改善幅度','以項目可評估案件率計算相對下降百分比；前期0或缺分母不計。Fisher僅完整評估且兩期至少5件，探索性未校正。')],columns=METHODS.columns)],ignore_index=True)

def management_conclusion(g,phases,typ,ef,qf,cov):
    end=phases[0]+' → '+phases[-1]; rows=[]
    for _,r in ef[ef['比較階段'].eq(end)].iterrows(): rows.append({'訂單類型':typ,'改善對象':r['評估項目'],'改善前問題':r['前期'],'改善後結果':r['後期'],'改善判定':r['初步判定']})
    for lay in LAYERS[:4]:
        cv=cov[cov['塗層'].eq(lay)].set_index('改善階段'); n0=cv.loc[phases[0],'層別可評估案件數']; n1=cv.loc[phases[-1],'層別可評估案件數']; z=qf[qf['塗層'].eq(lay)&qf['比較階段'].eq(end)]
        if not n0 or not n1:
            rows.append({'訂單類型':typ,'改善對象':lay,'改善前問題':f'可評估 {n0}件','改善後結果':f'可評估 {n1}件','改善判定':'資料不足，無法判定'})
        elif z.empty:
            rows.append({'訂單類型':typ,'改善對象':lay,'改善前問題':f'可評估 {n0}件','改善後結果':f'可評估 {n1}件','改善判定':'未辨識具體異常；不可推論無異常'})
        else:
            for _,r in z.iterrows(): rows.append({'訂單類型':typ,'改善對象':lay+'－'+r['異常項目'],'改善前問題':r['前期'],'改善後結果':r['後期'],'改善判定':r['初步判定']})
    for _,r in qf[qf['比較階段'].eq(end)&~qf['塗層'].isin(LAYERS[:4])].iterrows():
        rows.append({'訂單類型':typ,'改善對象':r['塗層']+'－'+r['異常項目'],'改善前問題':r['前期'],'改善後結果':r['後期'],'改善判定':r['初步判定']})
    return pd.DataFrame(rows)


# V37: persistent field-level review overlay. Source workbook is never modified.
REVIEW_SCHEMA=1
REVIEW_FIELDS=[c for c in EVENT_MAIN_COLUMNS if c not in ('事件編號',DATE)]
REVIEW_STATUS='人工確認狀態'

def review_scalar(v):
    if pd.isna(v): return None
    if isinstance(v,(np.bool_,bool)): return bool(v)
    if isinstance(v,(np.integer,int)): return int(v)
    if isinstance(v,(np.floating,float)): return float(v) if np.isfinite(v) else None
    if isinstance(v,(dt.date,dt.datetime,pd.Timestamp)): return v.isoformat()
    return str(v)

def review_keys(events,links):
    # Fingerprint source content, not Excel row number or mutable AI classifications.
    # A split, merge, source change, or indistinguishable duplicate must not inherit edits.
    fields=[DATE,'開始時間','結束時間',MIN,'停機代號說明',REMARK]
    keys={}
    for eid,g in links.groupby('事件編號',sort=False):
        payload=sorted(json.dumps([review_scalar(r.get(c)) for c in fields],ensure_ascii=False,separators=(',',':')) for _,r in g.iterrows())
        if payload: keys[str(eid)]=hashlib.sha256(('43CP|review-v1|'+json.dumps(payload,ensure_ascii=False,separators=(',',':'))).encode()).hexdigest()
    from collections import Counter
    counts=Counter(keys.values())
    return {eid:k for eid,k in keys.items() if counts[k]==1 and eid in set(events['事件編號'].astype(str))}

def review_validate(record):
    if not isinstance(record,dict) or not isinstance(record.get('fields'),dict) or type(record.get('confirmed')) is not bool: raise ValueError('確認紀錄格式錯誤')
    fields={}
    for c,v in record['fields'].items():
        if c not in REVIEW_FIELDS: raise ValueError('未知確認欄位')
        if c=='試塗次數':
            if v is not None and (type(v) not in (int,float) or not np.isfinite(v) or not 1<=v<=1000 or v%1): raise ValueError('試塗次數須為正整數')
        elif c==MIN:
            if v is not None and (type(v) not in (int,float) or not np.isfinite(v) or v<0): raise ValueError('停機時間格式錯誤')
        elif c=='納入分析':
            if type(v) is not bool: raise ValueError('納入分析格式錯誤')
        elif v is not None and (not isinstance(v,str) or len(v)>20000): raise ValueError('文字欄位格式錯誤')
        if c in ('首次試塗結果','最終試塗結果') and v not in ('OK','NG','特採','特採待確認',UNKNOWN): raise ValueError('試塗結果格式錯誤')
        if c=='生產判定' and v not in ('可投產','不投產','退料','推定退料','暫緩投產','特採投產','特採待確認',UNKNOWN): raise ValueError('生產判定格式錯誤')
        if c=='訂單類型' and v not in (NORMAL,MULTI): raise ValueError('訂單類型格式錯誤')
        if c=='資料狀態' and v not in ('已確認','待確認'): raise ValueError('資料狀態格式錯誤')
        fields[c]=v
    return {'fields':fields,'confirmed':record['confirmed'],'updated_at':str(record.get('updated_at',''))[:64]}

def review_apply(events,keys,records):
    d=events.copy(); d[REVIEW_STATUS]='系統判定'; d['人工確認']=False
    for i,r in d.iterrows():
        k=keys.get(str(r['事件編號'])); rec=records.get(k)
        if not k: d.at[i,REVIEW_STATUS]='來源識別衝突，待確認'; continue
        if not rec or not (rec['fields'] or rec['confirmed']): continue
        for c,v in rec['fields'].items():
            if c in d.columns: d.at[i,c]=v
        if '試塗次數' in rec['fields']:
            d.at[i,'次數判定方式']='人工確認'; d.at[i,'次數判定依據']='人工確認紀錄（原始紀錄保留）'
        if '最終試塗結果' in rec['fields'] or '生產判定' in rec['fields']: d.at[i,'最終結果判定依據']='人工確認紀錄（原始紀錄保留）'
        d.at[i,'人工確認']=rec['confirmed']; d.at[i,REVIEW_STATUS]='人工已確認' if rec['confirmed'] else '人工已修正'
    return normalize_edits(d)

def review_changes(before,after,keys,records):
    old=before.set_index('事件編號'); new=after.set_index('事件編號'); updates={}; conflicts=[]
    for eid,r in new.iterrows():
        o=old.loc[eid]; changed={c:review_scalar(r[c]) for c in REVIEW_FIELDS if c in r.index and review_scalar(r[c])!=review_scalar(o[c])}
        checked=bool(r.get('人工確認',False)); was=bool(o.get('人工確認',False))
        if not changed and checked==was: continue
        k=keys.get(str(eid))
        if not k: conflicts.append(str(eid)); continue
        rec=records.get(k,{'fields':{},'confirmed':False}); fields=dict(rec['fields']); fields.update(changed)
        # Explicit confirmation freezes even unchanged fields. Ordinary edits freeze only touched fields.
        if checked: fields.update({c:review_scalar(r[c]) for c in REVIEW_FIELDS if c in r.index})
        updates[k]=review_validate({'fields':fields,'confirmed':checked,'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()})
    return updates,conflicts

def review_backup(records,namespace):
    return json.dumps({'schema':REVIEW_SCHEMA,'namespace':namespace,'records':records},ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')

def review_read_backup(raw,namespace):
    if len(raw)>20_000_000: raise ValueError('備份檔過大')
    obj=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(obj,dict) or obj.get('schema')!=REVIEW_SCHEMA or obj.get('namespace')!=namespace or not isinstance(obj.get('records'),dict): raise ValueError('備份版本或資料庫命名空間不符')
    out={}
    for k,v in obj['records'].items():
        if not re.fullmatch('[0-9a-f]{64}',k): raise ValueError('來源識別碼格式錯誤')
        out[k]=review_validate(v)
    return out

class ReviewRemote:
    # Supabase PostgREST; credentials stay on the server. No raw workbook/remarks are transmitted.
    def __init__(self,url,key,namespace):
        from urllib.parse import urlsplit
        url=url.rstrip('/'); p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment: raise ValueError('Supabase URL 必須為 HTTPS')
        if not key or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',namespace): raise ValueError('確認資料庫設定不完整')
        self.url=url+'/rest/v1/pvf_manual_reviews'; self.key=key; self.namespace=namespace
    def request(self,method,params,body=None):
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError,URLError
        headers={'apikey':self.key,'Authorization':'Bearer '+self.key,'Accept':'application/json','Content-Type':'application/json'}
        if method=='POST': headers['Prefer']='resolution=merge-duplicates,return=minimal'
        req=Request(self.url+'?'+urlencode(params),data=None if body is None else json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf-8'),headers=headers,method=method)
        try:
            with urlopen(req,timeout=12) as res: raw=res.read()
        except HTTPError as ex: raise RuntimeError(f'線上資料庫 HTTP {ex.code}') from None
        except (URLError,TimeoutError): raise RuntimeError('線上資料庫連線失敗') from None
        return json.loads(raw) if raw else None
    def load(self,keys):
        keys=sorted(set(keys)); out={}
        for i in range(0,len(keys),25):
            data=self.request('GET',{'select':'fingerprint,payload','namespace':'eq.'+self.namespace,'fingerprint':'in.('+','.join(keys[i:i+25])+')','limit':'25'})
            for r in data or []:
                if r['fingerprint'] in keys: out[r['fingerprint']]=review_validate(r['payload'])
        return out
    def save(self,records):
        # A single upsert request for the current batch; different events are never overwritten.
        if records: self.request('POST',{'on_conflict':'namespace,fingerprint'},[{'namespace':self.namespace,'fingerprint':k,'payload':review_validate(v)} for k,v in records.items()])



# Browser-local persistence (same app origin/browser). No external service required.
_BROWSER_HTML = r"""<!doctype html><html><body><script>
const send=(type,extra={})=>parent.postMessage({isStreamlitMessage:true,type,...extra}, '*');
let last=null;
window.addEventListener('message',e=>{
 if(e.source!==parent || e.data?.type!=='streamlit:render')return;
 const a=e.data.args, id=a.command.id;
 if(last===id)return; last=id;
 try {
   const name='pvf.manual.review.v1.'+a.namespace;
   const read=()=>{const x=JSON.parse(localStorage.getItem(name)||'{"schema":1,"records":{}}'); if(x.schema!==1||!x.records||typeof x.records!=='object'||Array.isArray(x.records))throw Error('Invalid stored record'); return x;};
   // Test storage access even for a new dataset, before allowing edits.
   const probe=name+'.probe'; localStorage.setItem(probe,'1'); if(localStorage.getItem(probe)!=='1')throw Error('Storage unavailable'); localStorage.removeItem(probe);
   let data=read();
   if(a.command.updates){
     for(const [k,v] of Object.entries(a.command.updates)) data.records[k]=v;
     localStorage.setItem(name,JSON.stringify(data));
     data=read();
     for(const [k,v] of Object.entries(a.command.updates))if(JSON.stringify(data.records[k])!==JSON.stringify(v))throw Error('Save verification failed');
   }
   send('streamlit:setComponentValue',{value:{id,ok:true,records:data.records},dataType:'json'});
 } catch(err){send('streamlit:setComponentValue',{value:{id,ok:false,error:String(err.message||err)},dataType:'json'});}
});
send('streamlit:componentReady',{apiVersion:1});send('streamlit:setFrameHeight',{height:0});
</script></body></html>"""

def browser_review_component(namespace,command):
    import tempfile
    from pathlib import Path
    import streamlit.components.v1 as components
    # Inline asset means replacing app.py alone is sufficient.
    path=Path(tempfile.gettempdir())/('pvf_review_component_'+hashlib.sha256(_BROWSER_HTML.encode()).hexdigest()[:16]); path.mkdir(exist_ok=True)
    (path/'index.html').write_text(_BROWSER_HTML,encoding='utf-8')
    component=components.declare_component('pvf_review_browser_v1',path=str(path))
    return component(namespace=namespace,command=command,key='pvf_browser_'+namespace,default=None)


def report_diagnostics(g, faults, assess, phases):
    """Descriptive management tables; preserve original events and denominators."""
    def stats(h):
        m=metrics(h); c=h['試塗次數']; t=h[MIN]; ok=c.gt(0)&np.isfinite(c)&t.ge(0)&np.isfinite(t)
        out={'案件數':len(h),'平均試塗次數':c.mean(),'首次合格率 (%)':m[RATES[0]],'平均停機 (分/件)':t.mean(),'最長停機 (分)':t.max(),'每次試塗關聯停機 (分/次)':t[ok].sum()/c[ok].sum() if ok.any() else np.nan,'最終合格率 (%)':m['試塗最終合格率 (%)'],'退料率 (%)':m['試塗退料率 (%)']}
        ns={'案件數':len(h),'平均試塗次數':int(c.notna().sum()),'首次合格率 (%)':m['首次結果確認件數'],'平均停機 (分/件)':int(t.notna().sum()),'最長停機 (分)':int(t.notna().sum()),'每次試塗關聯停機 (分/次)':int(ok.sum()),'最終合格率 (%)':m['最終結果確認件數'],'退料率 (%)':m['退料判定確認件數']}
        for layer in ['面漆','底漆']:
            a=assess[assess['事件編號'].isin(h['事件編號'])&assess['異常塗層'].eq(layer)&assess['可判定']].drop_duplicates('事件編號')
            key=layer+'異常紀錄率 (%)'; out[key]=ratio3(int(a['有記錄異常'].sum()),len(a)); ns[key]=len(a)
        return out,ns
    pairs=[(phases[i],phases[i+1]) for i in range(len(phases)-1)]
    if len(phases)>2: pairs.append((phases[0],phases[-1]))
    vals={p:stats(g[g['改善階段'].eq(p)]) for p in phases}
    overview=[]; changes=[]; timing=[]; matched=[]; cases=[]; primers=[]; first=[]; conclusions=[]; matched_summary=[]
    for key in vals[phases[0]][0]:
        row={'指標':key}
        for p,(v,n) in vals.items(): row[p]=f'{v[key]:.2f}（N={n[key]}）' if np.isfinite(v[key]) else '—'
        overview.append(row)
        for a,b in pairs:
            x,nx=vals[a]; y,ny=vals[b]; delta=y[key]-x[key]
            changes.append({'比較階段':a+' → '+b,'指標':key,'前期':x[key],'後期':y[key],'前期N':nx[key],'後期N':ny[key],'差值':delta,'差值單位':'百分點' if '(%)' in key else '原指標單位'})
    for p in phases:
        h=g[g['改善階段'].eq(p)]; c=h['試塗次數']; t=h[MIN]; q=h[c.gt(0)&np.isfinite(c)&t.ge(0)&np.isfinite(t)]; n=len(q); total=q[MIN].sum(); ct=q['試塗次數'].sum()
        timing.append({'改善階段':p,'有效案件數':n,'總試塗次數':ct if n else np.nan,'總停機(分)':total if n else np.nan,'次數/件':ct/n if n else np.nan,'停機/次(分)':total/ct if ct else np.nan,'停機/件(分)':total/n if n else np.nan,'排除單一最長案件後平均(分/件)':(total-q[MIN].max())/(n-1) if n>1 else np.nan})
    # Exact additive decomposition using the same jointly valid event set.
    decomposition=[]; tv={r['改善階段']:r for r in timing}
    for a,b in pairs:
        x,y=tv[a],tv[b]; c0,c1=x['次數/件'],y['次數/件']; t0,t1=x['停機/次(分)'],y['停機/次(分)']
        decomposition.append({'比較階段':a+' → '+b,'停機差值(分/件)':y['停機/件(分)']-x['停機/件(分)'],'次數變化關聯(分/件)':(c1-c0)*(t0+t1)/2,'每次時間變化關聯(分/件)':(t1-t0)*(c0+c1)/2})
    # Same paint, and for multi-PASS use only known identical PASS category.
    w=g[g['面漆代碼'].fillna('').ne('')&~g['面漆代碼'].str.contains(' / ',regex=False,na=False)].copy()
    multi=bool(len(g) and g['訂單類型'].iloc[0]==MULTI)
    if multi: w=w[w['PASS類別'].astype(str).str.match(r'^(第\d+PASS|單PASS|跨PASS \(.+\))$')&~w['PASS變更'].eq('是')]
    keys=['面漆代碼','PASS類別'] if multi else ['面漆代碼']
    for label,h in w.groupby(keys[0] if len(keys)==1 else keys):
        label=label if isinstance(label,tuple) else (label,)
        for a,b in pairs:
            l=h[h['改善階段'].eq(a)]; r=h[h['改善階段'].eq(b)]
            if l.empty or r.empty: continue
            x,nx=stats(l); y,ny=stats(r)
            for key in ['面漆異常紀錄率 (%)','首次合格率 (%)','平均試塗次數','平均停機 (分/件)']:
                matched.append(dict(zip(keys,label))|{'比較階段':a+' → '+b,'指標':key,'前期N':nx[key],'後期N':ny[key],'前期':x[key],'後期':y[key],'差值':y[key]-x[key],'判讀':'資料不足' if min(nx[key],ny[key])==0 else '樣本少，僅供觀察' if min(nx[key],ny[key])<5 else '觀察差異，非因果'})
    # Fixed equal weights per common paint/PASS stratum, same weights before/after.
    # Report the number of strata and valid events; not a causal estimate.
    md=pd.DataFrame(matched)
    if not md.empty:
        for (pair,key),h in md.groupby(['比較階段','指標'],sort=False):
            v=h[h['前期'].notna()&h['後期'].notna()&h['前期N'].gt(0)&h['後期N'].gt(0)]
            matched_summary.append({'比較階段':pair,'指標':key,'可比較組數':len(v),'前期N':int(v['前期N'].sum()),'後期N':int(v['後期N'].sum()),'前期等權平均':v['前期'].mean(),'後期等權平均':v['後期'].mean(),'差值':v['差值'].mean(),'小樣本組數':int((v[['前期N','後期N']].min(axis=1)<5).sum())})
    for p in phases:
        h=g[g['改善階段'].eq(p)]; top=set(h[h[MIN].notna()].nlargest(3,MIN)['事件編號']); q=h[h['試塗次數'].ge(4)|h['事件編號'].isin(top)]
        for _,e in q.sort_values(MIN,ascending=False).iterrows():
            f=faults[faults['事件編號'].eq(e['事件編號'])]; reasons=lambda z:'、'.join(dict.fromkeys(z['異常塗層']+'－'+z['異常內容']))
            cases.append({k:e.get(k,'') for k in ['事件編號',DATE,'改善階段','面漆代碼','底漆代碼','塗料批號','PASS類別','試塗次數',MIN,'最終試塗結果','生產判定']}|{'首次異常':reasons(f[f['試塗序次'].eq(1)]),'後續異常':reasons(f[f['試塗序次'].gt(1)]),'未定位異常':reasons(f[f['試塗序次'].isna()|f['試塗序次'].lt(1)])})
        a=assess[assess['事件編號'].isin(h['事件編號'])&assess['異常塗層'].eq('底漆')&assess['可判定']]; z=h[h['事件編號'].isin(a['事件編號'])]; z=z[z['底漆代碼'].fillna('').ne('')&~z['底漆代碼'].str.contains(' / ',regex=False,na=False)]
        for code,j in z.groupby('底漆代碼'):
            f=faults[faults['事件編號'].isin(j['事件編號'])&faults['異常塗層'].eq('底漆')]
            for reason,k in f.groupby('異常內容'):
                primers.append({'改善階段':p,'底漆代碼':code,'異常項目':reason,'異常案件數':k['事件編號'].nunique(),'可評估案件數':len(j),'異常紀錄率 (%)':ratio3(k['事件編號'].nunique(),len(j))})
        # Only observed first NG events, never infer missing fault records as absence.
        ng=h[h['首次試塗結果'].eq('NG')]; f=faults[faults['事件編號'].isin(ng['事件編號'])&faults['試塗序次'].eq(1)]
        for (layer,reason),k in f.groupby(['異常塗層','異常內容']): first.append({'改善階段':p,'塗層':layer,'首次NG異常':reason,'紀錄案件數':k['事件編號'].nunique(),'首次NG案件數':len(ng),'紀錄比例 (%)':ratio3(k['事件編號'].nunique(),len(ng))})
    for a,b in pairs:
        x,nx=vals[a]; y,ny=vals[b]
        for key in ['平均試塗次數','首次合格率 (%)','平均停機 (分/件)','面漆異常紀錄率 (%)','底漆異常紀錄率 (%)']:
            if not np.isfinite([x[key],y[key]]).all(): msg='資料不足，暫不評估'
            else: msg=f'{x[key]:.2f} → {y[key]:.2f}；差值 {y[key]-x[key]:+.2f}'+(' 個百分點' if '(%)' in key else '')+'；'+('樣本少，需持續追蹤' if min(nx[key],ny[key])<10 else '觀察差異，需核對色號及製程組成')
            conclusions.append({'比較階段':a+' → '+b,'評估項目':key,'觀察結果':msg})
    return {k:pd.DataFrame(v) for k,v in [('各階段改善總覽',overview),('各階段差值',changes),('每次試塗關聯停機',timing),('停機差值拆解',decomposition),('共同色號成效',matched),('共同色號等權摘要',matched_summary),('多次試塗及長停機',cases),('底漆異常專項',primers),('首次NG異常',first),('各階段管理結論',conclusions)]}

DIAG_NOTE='停機/次＝同時具有效次數及停機時間案件之總停機÷總試塗次數，含等待及調整；差值拆解為算術關聯，非因果。共同色號等權摘要＝各可比較色號（多PASS另依同工序）等權平均，非全部案件率；仍可能受其他製程條件影響。少量樣本僅供觀察。'

METHODS=pd.concat([METHODS,pd.DataFrame([('每次試塗關聯停機與差值拆解',DIAG_NOTE)],columns=METHODS.columns)],ignore_index=True)

def diagnostic_actions(r, phases):
    rows=[]; nt=r.get('new',{}).get('tables',{}).get('異常營運衝擊',pd.DataFrame())
    if not nt.empty:
        for _,v in nt.head(3).iterrows(): rows.append({'改善項目':v['異常項目'],'目前紀錄':f"{v['異常案件數']}/{v['面漆可評估案件數']}件；{v['異常案件率 (%)']:.2f}%",'後續確認':'核對色號、批號及現場異常原因；確認改善措施'})
    g=r['g']; h=g[g['改善階段'].eq(phases[-1])]; q=h[h['試塗次數'].notna()]; t=h[MIN].dropna()
    if len(q): rows.append({'改善項目':'多次試塗','目前紀錄':f'{int(q["試塗次數"].ge(4).sum())}/{len(q)}件（≥4次）','後續確認':'逐次核對異常及調整結果'})
    if len(t): rows.append({'改善項目':'長時間停機','目前紀錄':f'最長 {t.max():.2f} 分','後續確認':'追溯案件、等待及調整時間'})
    p=r['diag']['底漆異常專項'];
    if not p.empty and p['改善階段'].eq(phases[-1]).any(): rows.append({'改善項目':'底漆異常','目前紀錄':'當期有異常紀錄','後續確認':'核對底漆代碼、批號及異常項目'})
    return pd.DataFrame(rows)



COAT_GROUPS={'面漆 Topcoat':('面漆',),'底漆 Primer coat':('底漆','背底漆')}
COAT_NOTE='異常案件紀錄率＝該層有異常紀錄之去重案件數／該層可評估案件數。底漆合併正面及背面底漆，重複事件只計一次；背面漆、層別未明、製程因素另列。未記錄不等於合格，無分母不當作0；改善幅度為相對下降率，非因果或產品不良率。'
def coating_focus(g,faults,assess,phases,links=None):
    """Auditable event-level matched-denominator layer comparison, independent of paint-code completeness."""
    groups={**COAT_GROUPS,'正面底漆 Front primer':('底漆',),'背面底漆 Back primer':('背底漆',)}
    rows=[]; reasons=[]; codes=[]; other=[]
    f=faults[faults['事件編號'].isin(g['事件編號'])]
    aa=assess[assess['事件編號'].isin(g['事件編號'])&assess['可判定']]
    def phase_stats(ids,layers,defect=None):
        valid=set(aa.loc[aa['事件編號'].isin(ids)&aa['異常塗層'].isin(layers),'事件編號'])
        h=f[f['事件編號'].isin(ids)&f['異常塗層'].isin(layers)]
        valid|=set(h['事件編號'])
        if defect is not None: h=h[h['異常內容'].eq(defect)]
        bad=set(h['事件編號'])
        known=g[g['事件編號'].isin(valid)].set_index('事件編號')['試塗次數']
        n=pd.to_numeric(h['試塗序次'],errors='coerce')
        valid_ord=n.ge(1)&n.le(pd.to_numeric(h['事件編號'].map(known),errors='coerce'))
        located=h[valid_ord].drop_duplicates(['事件編號','試塗序次','異常塗層','異常內容'])
        return {'全部案件數':len(ids),'可評估案件數':len(valid),'異常案件數':len(bad),
                '異常紀錄率 (%)':100*len(bad)/len(valid) if valid else np.nan,
                '已定位異常次數':len(located),'待核紀錄數':int((~valid_ord).sum())}
    ids_by_phase={p:set(g.loc[g['改善階段'].eq(p),'事件編號']) for p in phases}
    for label,layers in groups.items():
        cats=sorted(f.loc[f['異常塗層'].isin(layers),'異常內容'].unique())
        for phase,ids in ids_by_phase.items():
            rows.append({'塗層':label,'改善階段':phase,**phase_stats(ids,layers)})
            for cat in cats:
                reasons.append({'塗層':label,'異常項目':cat,'改善階段':phase,**phase_stats(ids,layers,cat)})
    # Same single explicit code on the corresponding layer only. No allocation to multiple codes.
    for label,layer,field in [('面漆 Topcoat','面漆','面漆代碼'),('正面底漆 Front primer','底漆','底漆代碼'),('背面底漆 Back primer','背底漆',None)]:
        if field:
            series=g.set_index('事件編號')[field].map(norm)
        else:
            data={}
            if links is not None:
                for _,ev in g.iterrows():
                    src=links[links['事件編號'].eq(ev['事件編號'])]
                    if '計入試塗停機' in src: src=src[src['計入試塗停機'].fillna(False)]
                    data[ev['事件編號']]=layer_materials(ev,src)['背底漆'][0]
            series=pd.Series(data,dtype=object)
        series=series[series.map(lambda c: bool(c and len(c.split(' / '))==1 and valid_material_code(c)))]
        for code in sorted(series.unique()):
            codeids=set(series[series.eq(code)].index)
            cats=sorted(f.loc[f['事件編號'].isin(codeids)&f['異常塗層'].eq(layer),'異常內容'].unique())
            for phase,ids in ids_by_phase.items():
                for cat in [None,*cats]:
                    codes.append({'塗層':label,'塗料代碼':code,'異常項目':cat or '全部異常','改善階段':phase,**phase_stats(ids&codeids,(layer,),cat)})
    for phase,ids in ids_by_phase.items():
        h=f[f['事件編號'].isin(ids)&~f['異常塗層'].isin(('面漆','底漆','背底漆'))]
        for (layer,cat),v in h.groupby(['異常塗層','異常內容']):
            other.append({'改善階段':phase,'其他塗層／製程':layer,'異常項目':cat,'紀錄案件數':v['事件編號'].nunique()})
    stats=['全部案件數','可評估案件數','異常案件數','異常紀錄率 (%)','已定位異常次數','待核紀錄數']
    def wide(data,keys):
        columns=keys+list(phases)+['差值 (百分點)','改善幅度 (%)','判讀']
        out=[]
        for key,h in data.groupby(keys,sort=False):
            if not isinstance(key,tuple): key=(key,)
            v=h.set_index('改善階段'); row=dict(zip(keys,key))
            for phase in phases:
                q=v.loc[phase]; rate=q['異常紀錄率 (%)']
                row[phase]=f'{rate:.2f}% ({int(q["異常案件數"])}/{int(q["可評估案件數"])})' if pd.notna(rate) else '— (無可評估資料)'
            x,y=v.loc[phases[0],'異常紀錄率 (%)'],v.loc[phases[-1],'異常紀錄率 (%)']
            delta=y-x
            status='無法比較' if pd.isna(delta) else '下降' if delta<0 else '上升' if delta>0 else '持平'
            if pd.notna(delta) and min(v.loc[phases[0],'可評估案件數'],v.loc[phases[-1],'可評估案件數'])<5: status+='（小樣本）'
            row.update({'差值 (百分點)':delta,'改善幅度 (%)':(x-y)/x*100 if pd.notna(delta) and x>0 else np.nan,'判讀':status})
            out.append(row)
        return pd.DataFrame(out,columns=columns)
    summary=pd.DataFrame(rows,columns=['塗層','改善階段',*stats])
    detail=pd.DataFrame(reasons,columns=['塗層','異常項目','改善階段',*stats])
    code=pd.DataFrame(codes,columns=['塗層','塗料代碼','異常項目','改善階段',*stats])
    return {'總覽':wide(summary,['塗層']),'異常比較':wide(detail,['塗層','異常項目']),
            '色號比較':wide(code,['塗層','塗料代碼','異常項目']),
            '分階段原始值':summary,'異常分階段':detail,'色號分階段':code,
            '其他未歸類':pd.DataFrame(other,columns=['改善階段','其他塗層／製程','異常項目','紀錄案件數'])}

def coating_focus_figs(cf,phases,typ):
    import plotly.graph_objects as go
    out={}
    colors=['#64748b','#27876c'] if len(phases)==2 else PHASE_COLORS
    def chart(q,key,cats):
        fig=go.Figure()
        for phase,color in zip(phases,colors):
            h=q[q['改善階段'].eq(phase)].set_index(key).reindex(cats)
            if not h['異常紀錄率 (%)'].notna().any(): continue
            labels=[f'{v:.2f}% ({int(k)}/{int(n)})' if pd.notna(v) else '' for v,k,n in zip(h['異常紀錄率 (%)'],h['異常案件數'],h['可評估案件數'])]
            fig.add_bar(x=h['異常紀錄率 (%)'],y=cats,orientation='h',name=phase,marker_color=color,text=labels,textposition='outside',customdata=np.column_stack([h['異常案件數'],h['可評估案件數']]),hovertemplate='%{y}<br>%{x:.2f}% (%{customdata[0]}/%{customdata[1]})<extra>%{fullData.name}</extra>')
        fig.update_layout(barmode='group')
        fig.update_xaxes(range=[0,100],ticksuffix='%',title='異常案件紀錄率 (%)')
        fig.update_yaxes(categoryorder='array',categoryarray=cats[::-1])
        return fig
    q=cf['分階段原始值']
    f=chart(q[q['塗層'].isin(COAT_GROUPS)],'塗層',list(COAT_GROUPS))
    if f.data: out[typ+'｜Topcoat 與 Primer coat 改善前後']=f
    for label in ['面漆 Topcoat','底漆 Primer coat','正面底漆 Front primer','背面底漆 Back primer']:
        h=cf['異常分階段']; h=h[h['塗層'].eq(label)]
        cats=h.groupby('異常項目')['異常案件數'].sum().sort_values(ascending=False).index.tolist()
        for i in range(0,len(cats),6):
            f=chart(h,'異常項目',cats[i:i+6])
            if f.data: out[typ+'｜'+label+' 異常改善前後'+(f' ({i//6+1})' if len(cats)>6 else '')]=f
    return out

METHODS=pd.concat([METHODS,pd.DataFrame([('Topcoat / Primer coat 改善比較',COAT_NOTE)],columns=METHODS.columns)],ignore_index=True)



TRIAL_NOTE='逐次分析以事件編號＋試塗序次為唯一鍵；同次可有多項異常，但同層同項僅計一次。底漆合計含正面、背面底漆，同次同項只計一次。異常紀錄率＝有該項已定位異常的試塗次數／已知總試塗次數；非實際不良率，未記錄不代表無異常。試塗次數、結果、異常未確認者另列，未定位異常不計入次數。各階段紀錄完整度不同時，比例僅供描述比較。'
TRIAL_LAYERS={'面漆 Topcoat':('面漆',),'底漆 Primer coat':('底漆','背底漆'),'正面底漆 Front primer':('底漆',),'背面底漆 Back primer':('背底漆',)}
TRIAL_KEY=['事件編號','試塗序次']
def trial_quality_analysis(g,ledger,faults,phases):
    """One row per known attempt; ordinal-specific documented faults only."""
    ev=g.drop_duplicates('事件編號')
    base=ledger[ledger['事件編號'].isin(ev['事件編號'])].copy().drop_duplicates(TRIAL_KEY)
    base=base.merge(ev[['事件編號','底漆代碼','試塗次數','首次試塗結果','最終試塗結果']],on='事件編號',how='left',validate='many_to_one')
    # A one-attempt event with contradictory first/final results needs confirmation.
    # A final event outcome is never automatically a trial outcome.
    conflict=base['試塗次數'].eq(1)&base['首次試塗結果'].isin(['OK','NG'])&base['最終試塗結果'].isin(['OK','NG'])&base['首次試塗結果'].ne(base['最終試塗結果'])
    base.loc[conflict,'試塗結果']=UNKNOWN
    base.loc[conflict,'結果依據']='單次事件首次／最終結果矛盾，待核對'
    base['試塗結果']=base['試塗結果'].where(base['試塗結果'].isin(['OK','NG','特採','特採待確認']),UNKNOWN)
    f=faults[faults['事件編號'].isin(ev['事件編號'])].copy()
    f['試塗序次']=pd.to_numeric(f['試塗序次'],errors='coerce')
    phase_map=ev.set_index('事件編號')['改善階段']
    f['改善階段']=f['事件編號'].map(phase_map)
    f=f.merge(base[TRIAL_KEY].assign(_matched=True),on=TRIAL_KEY,how='left',validate='many_to_one')
    pending=f[f['_matched'].ne(True)].drop(columns='_matched').copy()
    pending['待核原因']=np.where(pending['試塗序次'].isna(),'異常試塗序次未確認','無對應已知試塗次序／超出確認次數')
    loc=f[f['_matched'].eq(True)].drop(columns='_matched').drop_duplicates(TRIAL_KEY+['異常塗層','異常內容'])
    # Attach only matched fault records; never copy event-level fault labels to attempts.
    def names(h,include_layer=False):
        if include_layer: return '；'.join(dict.fromkeys(h['異常塗層']+'：'+h['異常內容']))
        return '；'.join(dict.fromkeys(h['異常內容']))
    layer_cols={'面漆異常 Topcoat':('面漆',),'正面底漆異常':('底漆',),'背面底漆異常':('背底漆',),'底漆異常 Primer':('底漆','背底漆')}
    for col,layers in layer_cols.items():
        h=loc[loc['異常塗層'].isin(layers)]
        group={k:names(v,col=='底漆異常 Primer') for k,v in h.groupby(TRIAL_KEY)}
        base[col]=[group.get(k,'未記錄') for k in base[TRIAL_KEY].itertuples(index=False,name=None)]
    others=loc[~loc['異常塗層'].isin(('面漆','底漆','背底漆'))]
    group={k:names(v,True) for k,v in others.groupby(TRIAL_KEY)}
    base['其他／層別未明異常']=[group.get(k,'未記錄') for k in base[TRIAL_KEY].itertuples(index=False,name=None)]
    pending_ids=set(pending['事件編號'])
    base['異常序次待核']=np.where(base['事件編號'].isin(pending_ids),'同事件有未定位異常（不分配至本次）','')
    observed=set(loc[TRIAL_KEY].itertuples(index=False,name=None))
    base['異常紀錄狀態']=['有已定位異常' if k in observed else '無逐次異常紀錄（非確認無異常）' for k in base[TRIAL_KEY].itertuples(index=False,name=None)]
    base=base.sort_values([DATE,'事件編號','試塗序次']).reset_index(drop=True)
    summary=[]; counts=[]; detail=[]; code=[]
    valid_codes={'面漆 Topcoat':'面漆代碼','正面底漆 Front primer':'底漆代碼'}
    def count_keys(h): return len(h[TRIAL_KEY].drop_duplicates())
    def stats(h,n):
        k=count_keys(h); return {'已定位異常試塗次數':k,'已知總試塗次數':n,'異常紀錄率 (%)':100*k/n if n else np.nan}
    for phase in phases:
        b=base[base['改善階段'].eq(phase)]; h=loc[loc['改善階段'].eq(phase)]; e=ev[ev['改善階段'].eq(phase)]
        n=len(b); ok=int(b['試塗結果'].eq('OK').sum()); ng=int(b['試塗結果'].eq('NG').sum()); special=int(b['試塗結果'].isin(['特採','特採待確認']).sum())
        summary.append({'改善階段':phase,'已知總試塗次數':n,'OK次數':ok,'NG次數':ng,'特採／待確認次數':special,'結果未確認次數':n-ok-ng-special,'有定位異常試塗次數':count_keys(h),'無定位異常紀錄次數':n-count_keys(h),'試塗次數未確認案件':int(e['試塗次數'].isna().sum()),'未定位異常紀錄數':int(pending['改善階段'].eq(phase).sum())})
        for label,layers in TRIAL_LAYERS.items():
            all_layer=loc[loc['異常塗層'].isin(layers)]
            q=h[h['異常塗層'].isin(layers)]
            counts.append({'塗層':label,'改善階段':phase,**stats(q,n)})
            for defect in sorted(all_layer['異常內容'].unique()):
                detail.append({'塗層':label,'異常項目':defect,'改善階段':phase,**stats(q[q['異常內容'].eq(defect)],n)})
            if label not in valid_codes: continue
            field=valid_codes[label]; values=base[field].map(norm)
            for c in sorted(values[values.map(lambda v: bool(v and ' / ' not in v and valid_material_code(v)))].unique()):
                sub=b[b[field].map(norm).eq(c)]
                subkeys=sub[TRIAL_KEY]
                ff=q.merge(subkeys,on=TRIAL_KEY,how='inner')
                cf=all_layer.merge(base.loc[values.eq(c),TRIAL_KEY],on=TRIAL_KEY,how='inner')
                for defect in ['全部異常']+sorted(cf['異常內容'].unique()):
                    hh=ff if defect=='全部異常' else ff[ff['異常內容'].eq(defect)]
                    code.append({'塗層':label,'塗料代碼':c,'異常項目':defect,'改善階段':phase,**stats(hh,len(sub))})
    statcols=['已定位異常試塗次數','已知總試塗次數','異常紀錄率 (%)']
    counts=pd.DataFrame(counts,columns=['塗層','改善階段',*statcols])
    detail=pd.DataFrame(detail,columns=['塗層','異常項目','改善階段',*statcols])
    code=pd.DataFrame(code,columns=['塗層','塗料代碼','異常項目','改善階段',*statcols])
    def wide(frame,keys):
        out=[]
        for k,h in frame.groupby(keys,sort=False):
            if not isinstance(k,tuple): k=(k,)
            row=dict(zip(keys,k)); h=h.set_index('改善階段')
            for phase in phases:
                a=h.loc[phase]; v=a['異常紀錄率 (%)']; n=int(a['已知總試塗次數']); hits=int(a['已定位異常試塗次數'])
                row[phase]=f'{hits}/{n}次 ({v:.2f}%)' if n else '—'
            pre=h.loc[phases[0],'異常紀錄率 (%)']; post=h.loc[phases[-1],'異常紀錄率 (%)']
            row['差值 (百分點)']=post-pre; row['相對下降 (%)']=(pre-post)/pre*100 if pd.notna(pre) and pd.notna(post) and pre>0 else np.nan
            out.append(row)
        return pd.DataFrame(out,columns=[*keys,*phases,'差值 (百分點)','相對下降 (%)'])
    return {'逐次異常明細':base,'各階段試塗總覽':pd.DataFrame(summary),'塗層逐次比較':wide(counts,['塗層']),'異常逐次比較':wide(detail,['塗層','異常項目']),'色號逐次比較':wide(code,['塗層','塗料代碼','異常項目']),'塗層逐次原始統計':counts,'異常逐次原始統計':detail,'色號逐次原始統計':code,'未定位異常':pending,'已定位異常來源':loc,'次數未確認案件':unknown_count_view(ev)}

def trial_quality_figs(tq,phases,typ):
    import plotly.graph_objects as go
    out={}; colors=['#64748b','#27876c'] if len(phases)==2 else PHASE_COLORS
    x=tq['各階段試塗總覽']
    if int(x['已知總試塗次數'].sum())>0:
        f=go.Figure()
        for p,color in zip(phases,colors):
            v=int(x.loc[x['改善階段'].eq(p),'已知總試塗次數'].iloc[0])
            if v: f.add_bar(x=[p],y=[v],name=p,marker_color=color,text=[str(v)+'次'],textposition='outside')
        f.update_layout(showlegend=False); f.update_yaxes(title='已知總試塗次數 (次)',range=[0,max(1,int(x['已知總試塗次數'].max())*1.3)])
        out[typ+'｜各階段已知總試塗次數']=f
    def plot(h,key,cats):
        f=go.Figure()
        for p,color in zip(phases,colors):
            d=h[h['改善階段'].eq(p)].set_index(key).reindex(cats)
            if not d['異常紀錄率 (%)'].notna().any(): continue
            y=d['異常紀錄率 (%)']; label=[f'{int(k)}/{int(n)}次 ({v:.2f}%)' if pd.notna(v) else '' for k,n,v in zip(d['已定位異常試塗次數'],d['已知總試塗次數'],y)]
            f.add_bar(x=y,y=cats,name=p,marker_color=color,orientation='h',text=label,textposition='outside')
        f.update_layout(barmode='group'); f.update_xaxes(range=[0,100],ticksuffix='%',title='逐次異常紀錄率 (%)')
        f.update_yaxes(categoryorder='array',categoryarray=cats[::-1])
        return f
    h=tq['塗層逐次原始統計']; cats=list(TRIAL_LAYERS)[:2]
    f=plot(h[h['塗層'].isin(cats)],'塗層',cats)
    if f.data: out[typ+'｜Topcoat 與 Primer 逐次異常比較']=f
    for label in TRIAL_LAYERS:
        h=tq['異常逐次原始統計']; h=h[h['塗層'].eq(label)]
        cats=h.groupby('異常項目')['已定位異常試塗次數'].sum().sort_values(ascending=False).index.tolist()
        for i in range(0,len(cats),6):
            f=plot(h,'異常項目',cats[i:i+6])
            if f.data: out[typ+'｜'+label+' 逐次異常'+(f' ({i//6+1})' if len(cats)>6 else '')]=f
    return out

METHODS=pd.concat([METHODS,pd.DataFrame([('逐次試塗品質分析',TRIAL_NOTE)],columns=METHODS.columns)],ignore_index=True)

def main():
    import streamlit as st
    import plotly.graph_objects as go
    import plotly.express as px
    st.set_page_config(page_title='43CP PVF 試塗分析',layout='wide',initial_sidebar_state='expanded')
    st.markdown("<style>[data-testid='stMainBlockContainer'], .main .block-container {max-width: 100%; padding-left: 2rem; padding-right: 2rem;}</style>", unsafe_allow_html=True)
    st.title('43CP PVF 試塗效率與塗料品質改善成效分析系統')
    st.caption(f'{APP_VERSION}｜分析範圍：43CP PVF 試塗；自動選取原始資料工作表及辨識PVF。')
    pages=['Task 1｜資料擷取與確認','Task 2｜試塗效率改善分析','Task 3｜塗料品質改善分析','Task 4｜改善成效與結論','分析報告輸出']
    # V3: horizontal navigation in the main (right) workspace.
    # Keep the full page values and the existing session-state key unchanged.
    nav_labels=dict(zip(pages,['Task 1｜資料整理','Task 2｜試塗效率','Task 3｜品質改善','Task 4｜改善結論','報告輸出']))
    page=st.radio('功能導覽',pages,format_func=lambda p:nav_labels[p],horizontal=True,key='task_navigation_v25',label_visibility='collapsed')
    st.divider()
    with st.sidebar:
        st.header('原始資料上傳')
        upload=st.file_uploader('上傳原始Excel資料',type=['xlsx','xls'],key='source_upload')
    if upload is None:
        st.info('請在左側上傳Excel，先於Task 1確認試塗資料，再切換至其他Task。')
        st.stop()
    raw=upload.getvalue(); fileid=hashlib.sha256(raw).hexdigest()[:16]
    @st.cache_data(show_spinner=False)
    def source_sheet(b,version): return choose_source_sheet(b)
    @st.cache_data(show_spinner=False)
    def load(b,s,version):
        df=pd.read_excel(io.BytesIO(b),sheet_name=s); e,t,l,c,a=parse_source(df,s,selected_pvf=False)
        excluded=e['面漆代碼'].fillna('').str.contains(r'(?<![A-Z0-9])TSBGPC8NQ(?![A-Z0-9])',regex=True,case=False)
        a['非PVF排除案件數']=int(excluded.sum()); e=e.loc[~excluded].copy(); ids=set(e['事件編號']); t=t[t['事件編號'].isin(ids)].copy(); l=l[l['事件編號'].isin(ids)].copy()
        a.update({'PVF試塗案件數':len(e),'PVF試塗來源紀錄筆數':len(l),'PVF自動合併紀錄筆數':max(0,len(l)-len(e)),'PVF待確認案件數':int(e['資料狀態'].eq('待確認').sum())})
        used=l['PVF判定依據'].fillna('').str.split(' / ')
        for label in list(a):
            if label.endswith('辨識筆數'): a[label]=int(used.map(lambda x:label[:-4] in x).sum())
        f,_=extract_faults(e,l,t); tags=f.groupby('事件編號')['異常內容'].agg(lambda x:' / '.join(dict.fromkeys(x)))
        e['原始群組標籤']=e['異常標籤']; e['異常標籤']=e['事件編號'].map(tags).fillna(''); return e,t,l,c,a
    try:
        with st.spinner('自動選取原始工作表及擷取PVF試塗紀錄…'):
            sheet=source_sheet(raw,APP_VERSION)
            events,details,links,candidates,audit=load(raw,sheet,APP_VERSION)
        source_mode='自動辨識PVF'
        st.sidebar.caption('資料工作表：'+sheet+'｜PVF自動辨識')
    except Exception as ex: st.error(f'讀取失敗：{ex}'); st.stop()
    if events.empty: st.warning('未找到PVF試塗候選事件。請檢查欄位或原始備註。'); st.stop()
    key=APP_VERSION+'_'+fileid+'_'+sheet
    keys=review_keys(events,links)
    remote=None; namespace='43cp-pvf'; config_error=''
    try:
        config=st.secrets.get('pvf_review',{})
    except Exception: config={}
    try:
        namespace=str(config.get('namespace','43cp-pvf'))
        if config.get('url') or config.get('service_role_key'):
            remote=ReviewRemote(str(config.get('url','')),str(config.get('service_role_key','')),namespace)
    except Exception: config_error='線上資料庫設定錯誤，請檢查 Secrets。'
    state=st.session_state.setdefault('pvf_review_store_v1',{})
    store=state.setdefault(namespace,{'records':{},'pending':{},'loaded':set(),'error':''})
    records=store['records']; pending_sync=store['pending']
    # With no configured remote, block edits until the browser confirms storage access.
    browser_ready=False; browser_failed=False
    if not remote:
        import uuid
        command=store.setdefault('browser_command',{'id':uuid.uuid4().hex})
        ack=browser_review_component(namespace,command)
        if not isinstance(ack,dict) or ack.get('id')!=command['id']:
            st.info('正在讀取／儲存瀏覽器人工確認紀錄，請勿重新整理。')
            st.stop()
        if ack.get('ok'):
            try:
                loaded=review_read_backup(json.dumps({'schema':REVIEW_SCHEMA,'namespace':namespace,'records':ack['records']},ensure_ascii=False).encode(),namespace)
                if store.get('browser_ack')!=command['id']:
                    records.clear(); records.update(loaded); pending_sync.clear()
                    store['browser_ack']=command['id']; store['error']=''
                    if command.get('updates'):
                        st.session_state['review_notice']=f'瀏覽器儲存成功（已讀回驗證）：{len(command["updates"])} 件。'
                    st.session_state.pop('dataset_key',None)
                    if command.get('updates'):
                        # Retire write commands after acknowledgement to prevent replay on iframe remount.
                        store['browser_command']={'id':uuid.uuid4().hex}; st.rerun()
                browser_ready=True
            except Exception:
                browser_failed=True; store['error']='瀏覽器確認紀錄格式錯誤，未覆蓋舊資料。'
        else:
            browser_failed=True; store['error']='瀏覽器儲存失敗／無法讀取。請勿重新整理，先下載備份或重試。'
        if browser_failed:
            st.error(store['error'])
            if pending_sync:
                st.download_button('下載尚未儲存的確認備份',review_backup(records,namespace),'PVF_人工確認紀錄.json',mime='application/json')
            if st.button('重試瀏覽器儲存／讀取'):
                store['browser_command']={'id':uuid.uuid4().hex,**({'updates':dict(pending_sync)} if pending_sync else {})}; st.rerun()
            st.warning('目前禁止人工修正，避免再次遺失。可檢查瀏覽器網站儲存權限。')
    existing=st.session_state.get('edited')
    new_dataset=st.session_state.get('dataset_key')!=key or not isinstance(existing,pd.DataFrame) or not set(events.columns).issubset(existing.columns)
    if new_dataset:
        if remote:
            store['loaded'].discard(key)
            try:
                loaded=remote.load(keys.values())
                for k in keys.values():
                    if k not in pending_sync: records.pop(k,None)
                records.update({k:v for k,v in loaded.items() if k not in pending_sync}); store['error']=''; store['loaded'].add(key)
            except Exception: store['error']='無法讀取線上確認紀錄；目前可能未套用歷史結果。'
        st.session_state['dataset_key']=key; st.session_state['edited']=review_apply(events,keys,records); st.session_state['editor_version']=0
        st.session_state.pop('v26_exports',None)
    def refresh_review():
        st.session_state['edited']=review_apply(events,keys,records); st.session_state['editor_version']+=1
        for k in ('word_report','excel_report','v26_exports'): st.session_state.pop(k,None)
    def sync_review():
        if not remote: return False
        if key not in store['loaded']:
            store['error']='尚未成功讀取線上紀錄，為避免覆蓋舊資料，請先重新讀取。'; return False
        try:
            remote.save(dict(pending_sync)); pending_sync.clear(); store['error']=''; return True
        except Exception: store['error']='線上儲存失敗；修正仍在本次工作階段，請下載備份或重試。'; return False
    def persist_updates(updates):
        records.update(updates); pending_sync.update(updates)
        if remote: return sync_review()
        if updates:
            import uuid
            store['browser_command']={'id':uuid.uuid4().hex,'updates':dict(pending_sync)}
        return False
    if config_error: st.warning(config_error)
    if store['error']: st.warning(store['error'])
    if remote and pending_sync: st.warning(f'尚有 {len(pending_sync)} 件人工確認未同步。')
    if not remote: st.sidebar.caption('人工確認：瀏覽器儲存（同裝置／同瀏覽器）' if browser_ready else '人工確認：儲存未就緒')
    else: st.sidebar.caption('人工確認：線上資料庫' + ('（待同步）' if pending_sync else ''))
    if page==pages[0]:
        st.header('Task 1｜資料擷取與確認')
        st.caption('TSBGPC8NQ 為非PVF；排除於各Task及分析報告；原始Excel及既有人工確認儲存紀錄不變。')
        with st.expander('資料稽核與事件確認（建議先檢查）',expanded=True):
            cs=st.columns(4)
            for c,(label,val) in zip(cs,[('PVF試塗案件數',len(events)),('PVF來源紀錄筆數',len(links)),('PVF自動合併紀錄筆數',max(0,len(links)-len(events))),('PVF待確認案件數',audit['PVF待確認案件數'])]): c.metric(label,fmt(val))
            st.caption("僅顯示PVF試塗案件及其來源紀錄；PVF其他待核對紀錄不計入統計。含覆塗、試製或特殊核准者仍須確認。")
            st.info('分析工作表：'+sheet+'｜'+source_mode)
            st.caption('依PVF、PNB、批號及關聯紀錄自動辨識；符合單次或再試次數推定條件者自動納入次數KPI（保留判定依據）；合併及PASS變更需核對；交接時間不計入試塗停機。')
        active=sum(bool(records.get(k,{}).get('fields') or records.get(k,{}).get('confirmed')) for k in keys.values())
        st.caption(f'已套用人工確認／修正：{active} 件｜原始Excel不變。')
        if remote and key in store['loaded'] and not pending_sync:
            st.success('永久儲存已連線：直接修改下方表格並按儲存，下次載入相同來源時自動套用。')
        elif remote:
            st.warning('永久儲存尚未同步，請於進階管理重新讀取或重試同步。')
        elif browser_ready:
            st.success('瀏覽器儲存已就緒：修改後按儲存，確認成功後可F5或重新上傳原始Excel；同一瀏覽器自動還原。')
            st.caption('更換瀏覽器、裝置、App網址或清除網站資料可能無法還原；建議定期備份。')
        else:
            st.error('儲存未就緒，暫停人工修正。')
        if len(keys)<len(events): st.warning('部分來源紀錄無法唯一識別；不會自動儲存或套用，請核對原始資料。')
        if st.session_state.get('review_notice'):
            notice=st.session_state.pop('review_notice'); (st.success if notice.startswith(('永久儲存成功','瀏覽器儲存成功')) else st.info)(notice)
        edit=st.session_state['edited'].copy(); edit[DATE]=pd.to_datetime(edit[DATE],errors='coerce')
        statuses=['OK','NG','特採','特採待確認',UNKNOWN]
        cfg={'事件編號':st.column_config.TextColumn(disabled=True),'線別':st.column_config.TextColumn(disabled=True),'原始列號':st.column_config.TextColumn(disabled=True),REMARK:st.column_config.TextColumn(disabled=True,width='large'),'來源筆數':st.column_config.NumberColumn(disabled=True),'試塗次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),'已知至少次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),MIN:st.column_config.NumberColumn(min_value=0,format='%.2f'),'首次試塗結果':st.column_config.SelectboxColumn(options=statuses),'最終試塗結果':st.column_config.SelectboxColumn(options=statuses),'生產判定':st.column_config.SelectboxColumn(options=['可投產','不投產','退料','推定退料','暫緩投產','特採投產','特採待確認',UNKNOWN]),'最終結果判定依據':st.column_config.TextColumn(disabled=True,width='large'),'訂單類型':st.column_config.SelectboxColumn(options=[NORMAL,MULTI]),'資料狀態':st.column_config.SelectboxColumn(options=['已確認','待確認']),'主要異常':st.column_config.SelectboxColumn(options=[UNKNOWN,*REASONS.keys(),'其他']),'納入分析':st.column_config.CheckboxColumn(),'重複試塗':st.column_config.TextColumn(disabled=True)}
        cfg[DATE]=st.column_config.DatetimeColumn(disabled=True,format='YYYY-MM-DD'); cfg[REVIEW_STATUS]=st.column_config.TextColumn(disabled=True); cfg['人工確認']=st.column_config.CheckboxColumn(help='核對整筆結果後勾選；未勾選時只儲存有修改的欄位。')
        st.subheader('PVF 試塗次數已確認案件')
        st.caption('包含明確紀錄、合理推定與人工確認；待確認次數案件另列。兩表修正後按下方按鈕一次儲存。人工確認欄可勾選整筆已核對；異常標籤修正僅影響案件摘要，逐次異常圖仍依原始證據。')
        confirmed=edit[edit['試塗次數'].notna()].copy()
        pending=edit[edit['試塗次數'].isna()].copy()
        with st.form('edit_form_'+key+'_'+str(st.session_state['editor_version'])):
            st.caption(f'已確認次數：{len(confirmed)}件')
            edited_confirmed=st.data_editor(event_main_view(confirmed),column_order=[*EVENT_MAIN_COLUMNS,REVIEW_STATUS,'人工確認'],column_config=cfg,hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_known_'+key+'_'+str(st.session_state['editor_version']))
            st.subheader(f'試塗次數待確認案件（{len(pending)}件）')
            st.caption('請對照原始備註與判定依據；可直接填寫試塗次數，儲存後移至已確認表。其餘有效指標仍納入分析。')
            pending_view=unknown_count_view(pending)
            readonly=['已知至少次數','次數判定依據','原始列號',REMARK]
            edited_pending=st.data_editor(pending_view,column_order=[*EVENT_MAIN_COLUMNS,REVIEW_STATUS,'人工確認',*readonly],column_config={**cfg,'已知至少次數':st.column_config.NumberColumn(disabled=True),'次數判定依據':st.column_config.TextColumn(disabled=True,width='large')},hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_pending_'+key+'_'+str(st.session_state['editor_version']))
            saved=st.form_submit_button('儲存人工確認及修正',type='primary',disabled=bool((remote and key not in store['loaded']) or (not remote and not browser_ready)))
            st.caption('直接修改表格後按此按鈕；不需要另外上傳修正檔案。')
        if saved:
            merged=edit.set_index('事件編號',drop=False).copy()
            for supplied in [edited_confirmed,edited_pending]:
                supplied=supplied.set_index('事件編號',drop=False)
                for c in [*REVIEW_FIELDS,'人工確認']:
                    if c in supplied.columns and c in merged.columns: merged.loc[supplied.index,c]=supplied[c]
            try:
                edited=normalize_edits(merged.reset_index(drop=True))
                updates,conflicts=review_changes(edit,edited,keys,records)
                ok=persist_updates(updates) if updates else False
                refresh_review()
                st.session_state['review_notice']=(f'永久儲存成功：{len(updates)} 件，下次載入時自動套用。' if ok else (f'線上儲存失敗：{len(updates)} 件，請重試或下載備份，勿重新整理。' if remote else f'已提交 {len(updates)} 件，等待儲存確認；請勿重新整理。') if updates else '無新增修正。')+(' 無法唯一識別，未儲存：'+', '.join(conflicts) if conflicts else '')
                st.rerun()
            except ValueError as ex: st.error(str(ex))
        with st.expander('進階管理｜連線、備份與還原（選用）',expanded=False):
            st.caption('正常使用不需匯入JSON。同一瀏覽器會自動保留；備份供換裝置或清除網站資料時使用。')
            if remote:
                if st.button('重新讀取線上確認紀錄'):
                    try:
                        loaded=remote.load(keys.values())
                        for k in keys.values():
                            if k not in pending_sync: records.pop(k,None)
                        records.update({k:v for k,v in loaded.items() if k not in pending_sync}); store['error']=''; store['loaded'].add(key); refresh_review(); st.rerun()
                    except Exception: st.error('讀取失敗；保留本次資料。')
                if pending_sync and st.button('重試同步人工確認紀錄'):
                    if sync_review(): st.session_state['review_notice']='永久儲存成功：待同步紀錄已儲存。'
                    st.rerun()
            else:
                st.caption('管理員設定：請參考專案 README、supabase_setup.sql 與 secrets.example.toml。')
            backup=st.file_uploader('匯入歷史人工確認備份（JSON，選用）',type=['json'],key='review_backup_upload_'+key)
            if backup is not None and st.button('套用備份（同來源紀錄）',disabled=bool((remote and key not in store['loaded']) or (not remote and not browser_ready))):
                try:
                    imported=review_read_backup(backup.getvalue(),namespace)
                    applicable={k:v for k,v in imported.items() if k in set(keys.values()) and (k not in records or v.get('updated_at','')>records[k].get('updated_at',''))}
                    ok=persist_updates(applicable); refresh_review(); st.session_state['review_notice']=f'已匯入 {len(applicable)} 件；'+('已永久儲存。' if ok else '等待瀏覽器儲存確認。')+' 未匹配或較舊紀錄不覆蓋。'; st.rerun()
                except Exception as ex: st.error('備份匯入失敗：'+str(ex))
            st.download_button('下載人工確認備份 JSON',review_backup(records,namespace),'PVF_人工確認紀錄.json',mime='application/json')
        with st.expander('完整稽核與原始紀錄（需要時查看）',expanded=False):
            ed=normalize_edits(st.session_state['edited']);
            cov=metrics(ed); st.dataframe(pd.DataFrame([{'資料項目':'試塗次數','有效件數':cov['試塗次數確認件數']},{'資料項目':'首次結果','有效件數':cov['首次結果確認件數']},{'資料項目':'最終結果','有效件數':cov['最終結果確認件數']},{'資料項目':'退料判定','有效件數':cov['退料判定確認件數']},{'資料項目':'重複試塗','有效件數':cov['重複試塗確認件數']},{'資料項目':'停機時間','有效件數':cov['有效停機紀錄件數']}]).assign(總案件=len(ed)),hide_index=True)
            tabs=st.tabs(['完整案件稽核','PVF來源紀錄','PVF逐次紀錄（擷取證據）','PVF待核對試塗紀錄','PVF辨識統計'])
            for tab,table in zip(tabs,[ed,links,details,candidates,pd.DataFrame([audit])]):
                with tab: st.dataframe(table,use_container_width=True,hide_index=True)
        f1,_=extract_faults(ed,links,details)
        with st.expander('逐次具體異常辨識（原文與處置）'):
            st.dataframe(f1.merge(ed[['事件編號','訂單號碼']],on='事件編號',how='left'),hide_index=True,use_container_width=True)
        ledger=trial_ledger(ed,details,links); batch_summary=batch_trial_summary(ledger)
        with st.expander('逐次試塗明細與面漆批號追蹤',expanded=True):
            st.caption('同一事件可使用不同批號；同一批號可跨不同事件。僅有逐次來源證據的批號納入批號統計，不將事件總次數重複分配給各批號。')
            st.caption(f'逐次統計 {len(ledger)} 次｜批號已定位 {int(ledger["納入批號統計"].sum())} 次｜批號待核對 {int((~ledger["納入批號統計"]).sum())} 次')
            st.dataframe(batch_summary,hide_index=True,use_container_width=True)
            opts=['全部批號']+sorted(ledger.loc[ledger['納入批號統計'],'本次面漆批號'].unique().tolist())
            chosen_batch=st.selectbox('面漆批號追蹤',opts,key='batch_trace_'+key)
            display=ledger if chosen_batch=='全部批號' else ledger[ledger['本次面漆批號'].eq(chosen_batch)]
            st.dataframe(display.drop(columns=['試塗證據']),hide_index=True,use_container_width=True)
            with st.expander('逐次原始證據'):
                st.dataframe(display,hide_index=True,use_container_width=True)
        st.download_button('下載標準化資料與稽核 Excel',excel_bytes({**event_export_tables(ed),'具體異常明細':f1,'逐次試塗明細':ledger,'面漆批號統計':batch_summary,'試塗明細':details,'來源紀錄':links,'PVF待核對試塗紀錄':candidates,'資料稽核':pd.DataFrame([audit])}),'PVF_normalized.xlsx')
        with st.expander('還原自動擷取結果（清除本次資料人工修正）'):
            reset=st.checkbox('確認清除本次資料的已儲存人工確認紀錄')
            if st.button('清除並還原',disabled=not reset or bool((remote and key not in store['loaded']) or (not remote and not browser_ready))):
                updates={k:{'fields':{},'confirmed':False,'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()} for k in keys.values() if k in records}
                persist_updates(updates); refresh_review(); st.rerun()
    ed=normalize_edits(st.session_state['edited']); ed=ed[ed['納入分析'].fillna(False)&ed[DATE].notna()].copy()
    ed=ed[~ed['面漆代碼'].fillna('').str.contains(r'(?<![A-Z0-9])TSBGPC8NQ(?![A-Z0-9])',regex=True,case=False)].copy()
    if ed.empty: st.warning('無有效日期或納入分析案件。'); st.stop()
    lo,hi=ed[DATE].min().date(),ed[DATE].max().date()
    with st.sidebar:
        st.header('全域分析條件設定')
        order_type=st.selectbox('訂單類型',['全部訂單',NORMAL,MULTI],key='order_type_v10')
        # Keep the existing chart switch visible, directly below the global order filter.
        chart_type=st.radio('圖表顯示訂單類型',[NORMAL,MULTI],horizontal=True,key='chart_order_type',help='切換主要分析畫面；匯出報告保留全域篩選範圍的所有訂單類型。') if order_type=='全部訂單' else order_type
        overall=st.date_input('整體分析期間',(lo,hi),min_value=lo,max_value=hi,key='overall_'+key)
        st.subheader('改善期間設定')
        mode=st.selectbox('改善階段',['三階段','兩階段'],key='phase_mode_v18')
        phases=[A,B] if mode=='兩階段' else [A,'第一階段改善後','第二階段改善後']
        # Independent, manually typed inclusive date ranges; no default improvement dates.
        windows=[]; date_errors=[]; defaults=default_phase_windows(lo,hi,mode)
        for i,p in enumerate(phases):
            st.markdown('**'+p+'期間**')
            start_text=st.text_input('開始日期',value=defaults[i][0].strftime('%Y/%m/%d'),placeholder='YYYY/MM/DD',key=f'phase_start_{key}_{mode}_{i}')
            end_text=st.text_input('結束日期',value=defaults[i][1].strftime('%Y/%m/%d'),placeholder='YYYY/MM/DD',key=f'phase_end_{key}_{mode}_{i}')
            try:
                a,b=manual_date(start_text),manual_date(end_text)
                windows.append((a,b) if a and b else ())
            except (ValueError,OverflowError):
                windows.append(()); date_errors.append(p+'日期無效，請輸入 YYYY/MM/DD。')
        ready=all(len(w)==2 for w in windows)
        if date_errors: st.error('；'.join(date_errors))
        elif not ready: st.caption('輸入各階段起訖日期後（Enter），圖表與比較自動更新。')
        elif not all(w[0]<=w[1] for w in windows) or not all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1)): st.error('改善期間不可重疊，且開始日期不得晚於結束日期。')
        else: st.caption('改善期間已設定；跨月內界線將分段顯示。')
        with st.expander('進階篩選（選用）',expanded=False):
            passes=sorted(ed.loc[ed['訂單類型'].eq(MULTI),'PASS類別'].dropna().unique())
            pass_sel=st.multiselect('PASS類別',passes,default=passes) if order_type==MULTI else None
            primer=st.multiselect('底漆代碼',sorted(set(ed['底漆代碼'].fillna(''))-{''}))
            top=st.multiselect('面漆代碼',sorted(set(ed['面漆代碼'].fillna(''))-{''}))
            orderq=st.text_input('訂單號碼搜尋')
            only=st.checkbox('僅使用人工確認/已確認案件',False)
        with st.expander('各Task分析設定',expanded=False):
            period=st.radio('Task 2｜時間單位',['月','季','年'],index=0,horizontal=True,key='trend_unit_v11')


    d=ed.copy()
    d=d[~d['面漆代碼'].fillna('').str.contains(r'(?<![A-Z0-9])TSBGPC8NQ(?![A-Z0-9])',regex=True,case=False)].copy()
    if order_type!='全部訂單': d=d[d['訂單類型'].eq(order_type)]
    if pass_sel is not None: d=d[d['PASS類別'].isin(pass_sel)]
    if only: d=d[d['資料狀態'].eq('已確認')|d['人工確認'].eq(True)]
    if primer: d=d[d['底漆代碼'].isin(primer)]
    if top: d=d[d['面漆代碼'].isin(top)]
    if orderq: d=d[d['訂單號碼'].fillna('').str.contains(orderq,case=False,regex=False)]
    if len(overall)!=2: st.warning('請選擇完整整體分析期間。'); st.stop()
    d=d[d[DATE].between(pd.Timestamp(overall[0]),pd.Timestamp(overall[1]))].copy()
    valid=all(len(w)==2 and w[0]<=w[1] for w in windows) and all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1))
    d['改善階段']='未選期間'
    if valid and ready:
        for p,w in zip(phases,windows): d.loc[d[DATE].between(pd.Timestamp(w[0]),pd.Timestamp(w[1])),'改善階段']=p
    compare_d=d[d['改善階段'].isin(phases)].copy(); figures={}
    scoped_links=links[links['事件編號'].isin(d['事件編號'])]
    scoped_used=scoped_links['PVF判定依據'].fillna('').str.split(' / ')
    scoped_audit={'PVF試塗案件數':len(d),'PVF試塗來源紀錄筆數':len(scoped_links),'PVF自動合併紀錄筆數':max(0,len(scoped_links)-len(d)),'PVF待確認案件數':int(d['資料狀態'].ne('已確認').sum()),**{k+'辨識筆數':int(scoped_used.map(lambda x:k in x).sum()) for k in ['PVF關鍵字','PNB塗料代碼','塗料批號比對','關聯紀錄']}}
    tables={**event_export_tables(d),'試塗明細':details[details['事件編號'].isin(d['事件編號'])],'來源紀錄':scoped_links,'資料稽核':pd.DataFrame([scoped_audit])}
    available_types=set(d['訂單類型'])
    if chart_type not in available_types and available_types:
        requested_chart_type=chart_type
        chart_type=sorted(available_types)[0]
        if page!=pages[0]: st.info(f'目前篩選範圍內無{requested_chart_type}資料，圖表暫顯示{chart_type}。請調整分析條件。')
    render=True
    def show_table(name,df):
        tables[name]=df
        if not render: return
        if df.empty: st.info('無符合條件的資料。'); return
        st.dataframe(df.round(2),use_container_width=True,hide_index=True)
    def show_fig(name,fig):
        figures[name]=style_chart(name,fig)
        if not render: return
        if (fig.layout.meta or {}).get('impact_priority'):
            png=chart_png(name,fig)
            st.image(png,use_container_width=True)
            st.download_button('下載分組圖表 PNG',png,file_name=name+'.png',mime='image/png',key='impact_png_'+name)
            # Keep original interactive data access as an optional separate view.
            with st.expander('互動資料點（滑鼠查看詳細數據）'):
                interactive=go.Figure(fig)
                for trace in interactive.data: trace.update(mode='markers')
                interactive.update_layout(width=None,autosize=True)
                st.plotly_chart(interactive,use_container_width=True,config={'displaylogo':False,'responsive':True},key='chart_'+name)
                if st.checkbox('準備下載互動圖表 HTML',key='prepare_html_'+name):
                    st.download_button('下載互動圖表 HTML',chart_html(interactive,name),file_name=name+'.html',key='html_'+name)
            return
        # Native Streamlit Plotly rendering: one shared frontend runtime, no iframe/observer loop.
        view=go.Figure(fig)
        view.update_layout(width=None,autosize=True)
        # Dense labels remain available through hover and the statistics table.
        bars=[t for t in view.data if t.type=='bar']
        if bars and not (view.layout.meta or {}).get('pareto_percent'):
            horizontal=bars[0].orientation=='h'
            points=max((len(t.y) for t in bars if t.y is not None),default=0)
            if points*len(bars)>30 or (horizontal and points>8):
                for t in bars: t.update(textposition='none')
        st.plotly_chart(view,use_container_width=True,config={'displaylogo':False,'responsive':True,'toImageButtonOptions':{'format':'png','filename':name,'scale':2}},key='chart_'+name)
        st.caption('圖例固定間距；密集數值可於滑鼠提示及統計表查看。圖表PNG可使用右上角相機下載。')
        if st.checkbox('準備下載互動圖表 HTML',key='prepare_html_'+name):
            st.download_button('下載互動圖表 HTML',chart_html(fig,name),file_name=name+'.html',key='html_'+name)
    def bar(df,x,ys,stack=False):
        fig=go.Figure();
        for y in ys: fig.add_bar(x=df[x],y=df[y],name=y,text=df[y].map(fmt),textposition='auto')
        fig.update_layout(barmode='stack' if stack else 'group'); return fig
    def trends(df,x,ys):
        f=go.Figure();
        for y in ys: f.add_scatter(x=df[x],y=df[y],name=y,mode='lines+markers',connectgaps=False)
        return f
    if page==pages[0]: return
    if d.empty:
        st.info('無符合條件的資料。'); return
    if not (ready and valid):
        st.warning('請先在左側輸入正確且不重疊的改善期間。'); return
    if compare_d.empty:
        st.warning('設定改善期間內無符合條件的資料。'); return
    @st.cache_data(show_spinner=False)
    def get_quality(e,l,t,version):
        f,a=extract_faults(e,l,t); return f,quality_evidence(e,l,f,a)
    faults,assess=get_quality(d,scoped_links,details,APP_VERSION)
    types=[t for t in [NORMAL,MULTI] if t in set(d['訂單類型'])]
    export_page=page not in pages[:4]
    task3_page=page==pages[2]
    results={}; all_findings=[]; all_quality=[]; all_conclusions=[]; audits=[]; covers=[]; eff_numeric=[]
    for typ in types:
        g=compare_d[compare_d['訂單類型'].eq(typ)]; et=efficiency_table(g,phases); ef=efficiency_findings(g,phases,typ)
        qt,rt=quality_summary_v25(g,faults,assess,phases); qf=quality_findings(rt,phases,typ); cv=layer_coverage(g,assess,phases)
        conclusion=management_conclusion(g,phases,typ,ef,qf,cv)
        all_findings.append(ef); all_quality.append(qf); all_conclusions.append(conclusion); audits.append(rt.assign(訂單類型=typ)); covers.append(cv.assign(訂單類型=typ));
        eff_numeric.extend([{'訂單類型':typ,'改善階段':p,'平均試塗次數':g.loc[g['改善階段'].eq(p),'試塗次數'].mean(),**m} for p,m in phase_metrics(g,phases).items()])
        fset=efficiency_figs(g,phases,typ) if export_page or (page in (pages[1],pages[3]) and typ==chart_type) else {}; qset={}
        if fset: fset.update(management_trends(g,overall,phases,windows,typ))
        ta=top_coating_analysis(g,faults,assess,phases,scoped_links)
        diag=report_diagnostics(g,faults,assess,phases)
        cf=coating_focus(g,faults,assess,phases,scoped_links)
        results[typ]=dict(cf=cf,diag=diag,ta=ta,g=g,et=et,ef=ef,qt=qt,rt=rt,qf=qf,cv=cv,conclusion=conclusion,fset=fset,qset=qset)
    chosen=results[chart_type]; allc=pd.concat(all_conclusions,ignore_index=True); alle=pd.concat(all_findings,ignore_index=True); allq=pd.concat(all_quality,ignore_index=True)
    # Export all selected order types regardless of which page/chart has been opened.
    monthly,trendset=trend_figures(d,overall,period,chart_type,phases,windows)
    faultdetail=faults.merge(d[['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','改善階段']],on='事件編號',how='inner')
    rates=pd.concat(audits,ignore_index=True); coverage=pd.concat(covers,ignore_index=True)
    phase_table=pd.DataFrame([{'改善階段':p,'開始日期':w[0],'結束日期':w[1]} for p,w in zip(phases,windows)])
    tables={
      '改善成效總覽':allc,'試塗效率比較':pd.concat([v['et'].assign(訂單類型=k) for k,v in results.items()],ignore_index=True),
      '全部異常分階段統計':rates,'面漆異常分析':rates[rates['異常塗層'].eq('面漆')], '底漆異常分析':rates[rates['異常塗層'].eq('底漆')], '其他塗層與製程異常':rates[~rates['異常塗層'].isin(FOCUS_LAYERS)],
      '月別趨勢統計':monthly if period=='月' else trend_figures(d,overall,'月',chart_type,phases,windows)[0],
      'PVF試塗明細':d,'異常明細':faultdetail,'待確認資料':unknown_count_view(d),'計算公式':METHODS,
      '改善期間':phase_table,'各階段KPI原始數值':pd.DataFrame(eff_numeric),'各階段效率評估':alle,'各階段異常評估':allq,
      '塗層評估件數':coverage,'塗層判定證據':assess,'試塗來源紀錄':scoped_links,'逐次試塗證據':details[details['事件編號'].isin(d['事件編號'])],
      '多PASS工序比較':compare(compare_d[compare_d['訂單類型'].eq(MULTI)],phases,'PASS類別'),
      '預估節省停機時間':savings(compare_d,phases), '資料稽核':pd.DataFrame([scoped_audit])}
    for k in ['總覽','異常比較','色號比較','分階段原始值','異常分階段','色號分階段','其他未歸類']:
        tables['分層 '+k]=pd.concat([r['cf'][k].assign(訂單類型=typ) for typ,r in results.items()],ignore_index=True)
    ledger=trial_ledger(d,details,scoped_links)
    for typ,r in results.items():
        r['tq']=trial_quality_analysis(r['g'],ledger,faults,phases)
        for k,v in r['tq'].items(): tables[typ+' '+k]=v
    tables['逐次試塗明細']=ledger; tables['面漆批號統計']=batch_trial_summary(ledger); tables['逐次批號待核對']=ledger[~ledger['納入批號統計']]
    for typ,r in results.items():
        for field0,layer0 in [('面漆代碼','面漆'),('底漆代碼','底漆')]: tables[typ+' '+layer0+'代碼比較']=paint_comparison(r['g'],field0,phases)
    for label,k in [('面漆色號改善總表','summary'),('面漆色號異常比較','detail'),('面漆異常分階段統計','long'),('面漆色號分階段總計','phase_summary'),('面漆分析涵蓋稽核','audit'),('面漆異常追溯明細','trace')]:
        tables[label]=pd.concat([r['ta'][k].assign(訂單類型=typ) for typ,r in results.items()],ignore_index=True)
    tables['面漆異常統計表']=pd.concat([top_count_table(r['ta']['detail'],phases,r['ta']['summary']).assign(訂單類型=typ) for typ,r in results.items()],ignore_index=True)
    for typ,r in results.items():
        tables[typ+' 面漆異常簡表']=top_compact_table(r['ta']['detail'],phases,windows,r['ta']['summary'],r['g'])
    tables['面漆品質改善結論']=pd.concat([top_management(r['ta'],phases).assign(訂單類型=typ) for typ,r in results.items()],ignore_index=True)
    pass_rows=[]
    for typ,r in results.items():
        if not export_page and not (task3_page and typ==chart_type==MULTI): continue
        for pass_name,pg in r['g'].groupby('PASS類別',dropna=False):
            pa=top_coating_analysis(pg,faults,assess,phases,scoped_links)
            pass_rows.append(pa['detail'].assign(訂單類型=typ,PASS類別=pass_name))
    tables['面漆同PASS異常比較']=pd.concat(pass_rows,ignore_index=True) if pass_rows else pd.DataFrame()
    for typ,r in results.items():
        if not export_page and not ((task3_page or page==pages[3]) and typ==chart_type): continue
        r['new']=task3_new(r['g'],faults,assess,ledger,phases,windows,overall,typ,full_audit=export_page)
        for k,v in r['new']['tables'].items(): tables[typ+' '+k]=v
        if export_page: tables[typ+' 同色號比較']=paired_top_detail(r['ta'],phases)

    for typ,r in results.items():
        for label,frame in r['diag'].items(): tables[typ+' '+label]=frame
        r['actions']=diagnostic_actions(r,phases)
        tables[typ+' 後續改善方向']=r['actions']

    def comments(df, full=False):
        if df.empty: return ['無可比較資料。']
        a=df[df['比較階段'].eq(phases[0]+' → '+phases[-1])]
        if not full or len(phases)==2: return a['說明'].tolist() or ['無可比較資料。']
        keys=['塗層','異常項目'] if '塗層' in df.columns else ['評估項目']
        out=[]
        for _,sub in df.groupby(keys,sort=False):
            end=sub[sub['比較階段'].eq(phases[0]+' → '+phases[-1])]
            if end.empty: continue
            adjacent=sub[~sub['比較階段'].eq(phases[0]+' → '+phases[-1])]
            out.append(end.iloc[0]['說明']+' 階段變化：'+'；'.join(f'{r["比較階段"]}：{r["初步判定"]}' for _,r in adjacent.iterrows())+'。')
        return out or ['無可比較資料。']
    def display_comments(lines):
        for text in lines: st.write('• '+text)
    caution='異常紀錄率＝該層該類異常案件／具該層評估證據案件；已定位次數＝同事件、同次序、同層、同異常去重後次數，待核紀錄另列。製程與層別未明不假設層別有效分母。未記錄不代表無異常；層別不等於原料根因。'
    scope_note=f'{chart_type}｜改善階段：'+'；'.join(f'{p} {w[0]}～{w[1]}' for p,w in zip(phases,windows))
    if page==pages[1]:
        st.header('Task 2｜試塗效率改善分析'); st.caption(scope_note)
        st.subheader('改善前後實際試塗次數')
        show_table('各階段試塗總覽',chosen['tq']['各階段試塗總覽'])
        for name,fig in trial_quality_figs(chosen['tq'],phases,chart_type).items():
            if '各階段已知總試塗次數' in name: show_fig(name,fig)
        st.caption('次數按已確認試塗次數加總，未確認次數案件不估算。')
        st.subheader('改善前後試塗效率比較')
        for name,fig in chosen['fset'].items():
            if '月別' not in name and '平均試塗次數' not in name: show_fig(name,fig)
        with st.expander('每件平均試塗次數（輔助效率指標）'):
            for name,fig in chosen['fset'].items():
                if '平均試塗次數' in name and '月別' not in name: show_fig(name,fig)
        with st.expander('月別趨勢（補充）'):
            for name,fig in chosen['fset'].items():
                if '月別' in name: show_fig(name,fig)
        st.subheader('試塗時間改善來源分析')
        show_table('每次試塗關聯停機',chosen['diag']['每次試塗關聯停機'])
        show_table('停機差值拆解',chosen['diag']['停機差值拆解'])
        st.caption(DIAG_NOTE)
        with st.expander('多次試塗及長時間停機案件'):
            show_table('多次試塗及長停機',chosen['diag']['多次試塗及長停機'])
        st.caption('平均值僅使用有效案件；未確認不當作0。月別依實際改善日期切分，僅顯示有有效紀錄月份（非等時間距）；虛線為各階段有效案件加權平均。')
        with st.expander('統計數據與各階段逐項比較（稽核）'):
            show_table('效率比較',chosen['et']); st.dataframe(chosen['ef'].drop(columns=['訂單類型','說明']),hide_index=True,use_container_width=True)
        with st.expander('試塗次數待確認（追蹤用）'):
            pending=unknown_count_view(d[d['訂單類型'].eq(chart_type)])
            if not pending.empty: st.dataframe(pending,hide_index=True,use_container_width=True)
        if chart_type==MULTI:
            with st.expander('多PASS工序比較'):
                st.dataframe(tables['多PASS工序比較'],hide_index=True,use_container_width=True)
    elif page==pages[2]:
        st.header('Task 3｜Topcoat / Primer coat 品質改善成效'); st.caption(scope_note)
        cf=chosen['cf']; ta=chosen['ta']; new=chosen['new']; nt=new['tables']; g=chosen['g']
        tq=chosen['tq']; trial_figs=trial_quality_figs(tq,phases,chart_type)
        st.subheader('3.1 改善前後｜已知總試塗次數及結果')
        show_table('逐次試塗總覽',tq['各階段試塗總覽'])
        for name,fig in trial_figs.items():
            if '各階段已知總試塗次數' in name: show_fig(name,fig)
        st.subheader('3.2 每一次試塗及其異常明細')
        select_phase=st.radio('改善階段',['全部階段']+list(phases),horizontal=True,key='trial_phase_v55')
        rows=tq['逐次異常明細']
        if select_phase!='全部階段': rows=rows[rows['改善階段'].eq(select_phase)]
        only_fault=st.checkbox('僅顯示有異常紀錄或結果NG的試塗',False,key='trial_ng_v55')
        if only_fault: rows=rows[rows['異常紀錄狀態'].eq('有已定位異常')|rows['試塗結果'].eq('NG')]
        viewcols=['事件編號',DATE,'訂單號碼','改善階段','PASS類別','試塗序次','面漆代碼','底漆代碼','試塗結果','面漆異常 Topcoat','正面底漆異常','背面底漆異常','其他／層別未明異常','異常序次待核','結果依據']
        st.caption(f'符合篩選的逐次紀錄：{len(rows)} 次；同一事件可有多次試塗。')
        show_table('逐次品質明細',rows[viewcols])
        st.download_button('下載逐次試塗與異常 Excel',excel_bytes(tq),'逐次試塗異常分析.xlsx')
        st.subheader('3.3 Topcoat／Primer coat 逐次異常比較')
        show_table('塗層逐次比較',tq['塗層逐次比較'])
        for name,fig in trial_figs.items():
            if 'Topcoat 與 Primer 逐次異常比較' in name: show_fig(name,fig)
        label=st.radio('選擇塗層',list(TRIAL_LAYERS),horizontal=True,key='trial_layer_v55')
        show_table('異常逐次比較',tq['異常逐次比較'][tq['異常逐次比較']['塗層'].eq(label)].drop(columns='塗層'))
        for name,fig in trial_figs.items():
            if name.startswith(chart_type+'｜'+label+' 逐次異常'): show_fig(name,fig)
        st.caption(TRIAL_NOTE)
        st.subheader('3.4 同塗層／同色號逐次異常比較')
        code=tq['色號逐次比較']; labels=['正面底漆 Front primer'] if label=='底漆 Primer coat' else [label]
        show_table('色號逐次比較',code[code['塗層'].isin(labels)])
        st.caption('僅使用單一明確面漆／正面底漆代碼；背面底漆無逐次有效代碼時不做色號歸因。色號分母為該代碼事件之已知試塗次數。')
        with st.expander('待核對：異常次序、結果、試塗次數'):
            show_table('未定位異常',tq['未定位異常'])
            show_table('結果未確認試塗',tq['逐次異常明細'][tq['逐次異常明細']['試塗結果'].eq(UNKNOWN)])
            show_table('試塗次數未確認案件',tq['次數未確認案件'])
        if st.checkbox('顯示原有案件層級分析、Pareto及批號追蹤（補充）',False):
            st.caption(TOP_NOTE)
            st.subheader('3.1 各面漆色號改善前後異常統計表')
            c1,c2=st.columns(2)
            pair=c1.radio('色號範圍',['全部色號','僅前後期皆有案件（可對照）'],horizontal=True)
            mode=c2.radio('顯示方式',['僅顯示次數（預設）','次數（異常案件紀錄率 %）'],horizontal=True)
            selected=ta['summary']; td=ta['detail']
            if pair.startswith('僅'):
                selected=selected[(selected[phases[0]+'｜試塗案件數']>0)&(selected[phases[-1]+'｜試塗案件數']>0)]
                td=td[td['面漆代碼'].isin(selected['面漆代碼'])]
            ct=top_compact_table(td,phases,windows,selected,g)
            web=top_compact_table(td,phases,windows,selected,g,mode.startswith('次數'))
            if web.empty: st.info('無符合條件的資料。')
            else: st.markdown(top_compact_html(web),unsafe_allow_html=True)
            st.caption('件＝試塗事件（非去重訂單）；百分比＝異常案件／面漆可評估案件。標題為本訂單類型整體件數。')
            st.download_button('下載面漆異常統計 Excel',excel_bytes({'面漆異常統計':ct,'完整統計':top_count_table(td,phases,selected),'來源明細':ta['trace'][ta['trace']['面漆代碼'].isin(selected['面漆代碼'])]}),'面漆異常統計.xlsx')
            with st.expander('共同色號改善成效（多PASS同工序）'):
                show_table('共同色號等權摘要',chosen['diag']['共同色號等權摘要'])
                show_table('共同色號成效',chosen['diag']['共同色號成效'])
                st.caption(DIAG_NOTE)
            st.subheader('3.2 面漆異常改善前後比較')
            compare_figs=main_top_compare_figures(chosen['rt'],phases,chart_type)
            if not compare_figs: st.info('無可比較面漆異常紀錄。')
            else:
                for name,fig in compare_figs.items(): show_fig(name,fig)
            phase_coverage=chosen['cv'][chosen['cv']['塗層'].eq('面漆')]
            st.caption('｜'.join(f'{r["改善階段"]}：{int(r["層別可評估案件數"])}件' + ('（無可評估資料）' if not r['層別可評估案件數'] else '') for _,r in phase_coverage.iterrows()))
            st.caption(TOP_COMPARE_NOTE)
            st.subheader('3.3 面漆與底漆異常分析')
            lf=layer_management_fig(g,assess,phases,chart_type)
            if lf.data: show_fig(chart_type+'｜各塗層異常案件紀錄率',lf)
            st.caption('各層以其可評估案件為分母；各層可重複出現在同一事件，不加總為100%。')
            with st.expander('底漆異常專項及首次NG異常'):
                show_table('底漆異常專項',chosen['diag']['底漆異常專項'])
                show_table('首次NG異常',chosen['diag']['首次NG異常'])
            st.subheader('3.4 '+phases[-1]+'主要面漆品質異常')
            n_eval=int(nt['異常營運衝擊']['面漆可評估案件數'].iloc[0]) if not nt['異常營運衝擊'].empty else len(task3_scope(g[g['改善階段'].eq(phases[-1])],faults,assess)[0])
            st.caption(f'分析範圍：{phases[-1]}｜面漆可評估 {n_eval} 件；異常案件紀錄率非產品不良率。')
            for name,fig in new['figs'].items():
                if '面漆異常 Pareto' in name and fig.data: show_fig(name,fig)
            st.subheader('3.5 品質異常優先改善分析')
            for name,fig in new['figs'].items():
                if '異常項目與停機時間分析' in name and fig.data: show_fig(name,fig)
            st.caption(IMPACT_NOTE)
            st.caption('Pareto：僅統計當期面漆已確認試塗次序的異常，同事件、同次序、同異常去重；累積占比最高100%，未定位紀錄不納入。')
            if chart_type==MULTI:
                with st.expander('相同PASS比較（補充）'):
                    pt=tables['面漆同PASS異常比較']; pt=pt[pt['訂單類型'].eq(chart_type)] if not pt.empty else pt
                    if not pt.empty: pt=pt[(pt[phases[0]+'｜試塗案件數']>0)&(pt[phases[-1]+'｜試塗案件數']>0)&pt['PASS類別'].astype(str).str.match(r'^(第\d+PASS|單PASS)$')]
                    show_table('同PASS比較',pt[['PASS類別','面漆代碼','異常項目']+[p+'｜面漆案件紀錄率 (%)' for p in phases]+['面漆分母Fisher p值','面漆分母比較判定']] if not pt.empty else pt)
            st.subheader('3.6 面漆批號異常追蹤')
            all_batch=st.checkbox('顯示全部已確認批號異常（含單次）',False)
            bv=nt['面漆批號異常追蹤'].reindex(columns=BATCH_MAIN_COLS) if all_batch else repeated_batch_view(nt['面漆批號異常追蹤'])
            if bv.empty and not all_batch: st.info('未記錄已確認批號的重複異常。')
            else: show_table('面漆批號異常追蹤',bv)
            st.caption('僅納入逐次來源確認批號；未定位或批號待核資料另列，重複異常不等於批號造成。')
            if st.checkbox('顯示補充資料與統計檢定',False):
                paired=paired_top_detail(ta,phases)
                st.dataframe(paired.round(2),hide_index=True,use_container_width=True)
                mech=pd.concat([mechanism_rows(g[g['改善階段'].eq(p)],faults,assess).assign(改善階段=p) for p in phases],ignore_index=True)
                st.dataframe(mech.round(2),hide_index=True,use_container_width=True)
                st.dataframe(nt['批號待核'],hide_index=True,use_container_width=True)
                st.dataframe(td.round(2),hide_index=True,use_container_width=True)
                for k in ('phase_summary','audit','trace'): st.dataframe(ta[k],hide_index=True,use_container_width=True)
            if st.checkbox('顯示補充分析｜底漆、背漆、製程與原有圖表',False):
                st.caption(caution)
                pf=faults[faults['事件編號'].isin(g['事件編號'])]
                for name,fig in quality_figures_v26(chosen['rt'],pf,phases,chart_type).items(): show_fig(name,fig)
                show_table('品質比較',chosen['qt'].drop(columns=['每百次頻率變化率 (%)','頻率判定'],errors='ignore')); display_comments(comments(chosen['qf']))
                st.dataframe(chosen['cv'],hide_index=True,use_container_width=True)
                st.dataframe(chosen['qf'],hide_index=True,use_container_width=True)
                for layer0 in FOCUS_LAYERS: st.dataframe(tables[chart_type+' '+layer0+'代碼比較'],hide_index=True,use_container_width=True)
                st.dataframe(faultdetail[faultdetail['訂單類型'].eq(chart_type)],hide_index=True,use_container_width=True)
    elif page==pages[3]:
        st.header('Task 4｜改善成效與結論'); st.caption(scope_note)
        g=chosen['g']; m=phase_metrics(g,phases); a,b=phases[0],phases[-1]
        st.subheader('Topcoat / Primer coat 改善前後')
        show_table('逐次試塗改善總覽',chosen['tq']['各階段試塗總覽'])
        show_table('塗層改善結論',chosen['tq']['塗層逐次比較'])
        st.caption(TRIAL_NOTE)
        st.subheader('案件層級效率比較（補充）')
        st.caption('以下為原有案件層級及停機效率指標，不等同逐次異常紀錄率。')
        show_table('各階段改善總覽',chosen['diag']['各階段改善總覽'])
        if len(phases)==2: st.info('目前為兩階段比較；若需分別評估兩次改善，請設定三階段及實際日期。')
        show_table('各階段管理結論',chosen['diag']['各階段管理結論'])
        st.subheader('後續改善方向')
        show_table('後續改善方向',chosen['actions'])
        st.caption(DIAG_NOTE)
        with st.expander('改善成效追蹤表（統計驗證）'):
            show_table('改善成效追蹤表',chosen['conclusion'].drop(columns='訂單類型'))
        with st.expander('全部訂單類型結論（選用）'):
            st.dataframe(allc,hide_index=True,use_container_width=True)
        st.caption('沒有異常紀錄不等於沒有問題；比較前後資料品質及PASS、色號組成，才能進一步驗證塗料改善效果。')
    else:
        st.header('分析報告輸出'); st.caption('輸出涵蓋所有全域篩選訂單類型；不須先開啟各Task。Excel含完整稽核，Word為管理摘要，PNG及HTML可供簡報。')
        settings=f'{APP_VERSION}｜工作表 {sheet}｜43CP PVF｜整體期間 {overall[0]}～{overall[1]}｜訂單範圍 {order_type}｜'+ '；'.join(f'{p}：{w[0]}～{w[1]}' for p,w in zip(phases,windows))+f'｜納入 {len(d)}件，改善期間內 {len(compare_d)}件，未選期間 {len(d)-len(compare_d)}件。'
        include_extra=st.checkbox('另附各塗層補充分析及原有圖表（選用）',False)
        include_trends=st.checkbox('PPT另附月別趨勢',False)
        signature=hashlib.sha256((str(include_trends)+key+settings+d.to_json(date_format='iso',force_ascii=False)+str(period)+str(chart_type)+str(include_extra)).encode()).hexdigest()
        if st.button('產生 PPT、Word、Excel 與圖表',type='primary'):
            import zipfile
            with st.spinner('建立報告…'):
                sections=[]; report_figs={}
                for typ,r in results.items():
                    extra_quality=quality_figures_v26(r['rt'],faults[faults['事件編號'].isin(r['g']['事件編號'])],phases,typ) if include_extra else {}
                    compare_figs=main_top_compare_figures(r['rt'],phases,typ) if include_extra else {}
                    lf=layer_management_fig(r['g'],assess,phases,typ)
                    coat_figs=trial_quality_figs(r['tq'],phases,typ)
                    figset={**r['fset'],**coat_figs,**extra_quality,**compare_figs,**({typ+'｜各塗層異常案件紀錄率':lf} if include_extra else {}),**r['new']['figs']}; report_figs.update({n:style_chart(n,f) for n,f in figset.items() if f.data})
                    sections.append((typ+'｜試塗次數與停機時間',r['et'],comments(r['ef'],True),list(r['fset'])))
                    sections.append((typ+'｜各階段已知試塗次數與結果',r['tq']['各階段試塗總覽'],[TRIAL_NOTE],[]))
                    sections.append((typ+'｜Topcoat / Primer coat 逐次異常改善前後',r['tq']['塗層逐次比較'],[TRIAL_NOTE],list(coat_figs)))
                    sections.append((typ+'｜分層逐次異常項目比較',r['tq']['異常逐次比較'],[TRIAL_NOTE],[]))
                    if include_extra: sections.append((typ+'｜各塗層與製程品質改善',r['qt'].drop(columns=['每百次頻率變化率 (%)','頻率判定'],errors='ignore'),[caution,*comments(r['qf'],True)],[n for n in extra_quality if '異常紀錄率' not in n]))
                    if include_extra: sections.append((typ+'｜各面漆色號異常統計（案件層級）',top_compact_table(r['ta']['detail'],phases,windows,r['ta']['summary'],r['g']),[TOP_COUNT_NOTE],[]))
                    phase_coverage=r['cv'][r['cv']['塗層'].eq('面漆')]
                    coverage_note='｜'.join(f'{v["改善階段"]}：{int(v["層別可評估案件數"])}件'+('（無可評估資料）' if not v['層別可評估案件數'] else '') for _,v in phase_coverage.iterrows())
                    if include_extra: sections.append((typ+'｜面漆異常改善前後比較（案件層級）',None,[coverage_note,TOP_COMPARE_NOTE] if compare_figs else [coverage_note,'無可比較面漆異常紀錄。',TOP_COMPARE_NOTE],list(compare_figs)))
                    if include_extra: sections.append((typ+'｜各塗層異常案件紀錄率',None,[caution],[typ+'｜各塗層異常案件紀錄率']))
                    for label,frame in r['new']['tables'].items():
                        if label not in ('批號待核','季度趨勢','半年趨勢','面漆機制比較'): sections.append((typ+'｜'+label,None if label=='異常營運衝擊' else repeated_batch_view(frame) if label=='面漆批號異常追蹤' else frame,[IMPACT_NOTE+' Pareto僅納入已定位之面漆異常次數，累積占比不超過100%。' if label=='異常營運衝擊' else TASK3_NOTE],[n for n in r['new']['figs'] if (label=='異常營運衝擊' and ('異常項目與停機時間分析' in n or '面漆異常 Pareto' in n))]))
                    if include_extra: sections.append((typ+'｜塗層評估資料涵蓋情況' ,r['cv'],['各階段可評估件數與異常紀錄率的分母一致；評估涵蓋率不同可能影響比較。'],[]))
                    sections.append((typ+'｜統計檢定明細',r['ef'].drop(columns=['訂單類型','說明']),['比例差值區間單位為百分點，時間差值區間為分鐘；管理表使用相對變化率%。'],[]))
                    sections.append((typ+'｜改善成效與結論',r['conclusion'].drop(columns='訂單類型'),['統計比較為探索性；多項比較未校正，須驗證資料及製程組成。'],[]))
                for typ,r in results.items():
                    for label,frame in r['diag'].items(): sections.append((typ+'｜'+label,frame,[DIAG_NOTE],[]))
                    sections.append((typ+'｜後續改善方向',r['actions'],['待確認方向，非已證實根因。'],[]))
                word_figs=dict(report_figs)
                for typ in results:
                    _, extra=trend_figures(d,overall,period,typ,phases,windows)
                    extra={n:f for n,f in extra.items() if '待確認案件' in n}
                    for name,fig in extra.items():
                        if fig.data and name not in report_figs: report_figs[name]=style_chart(name,fig)
                pngs={}; failed=[]
                for name,fig in report_figs.items():
                    try: pngs[name]=chart_png(name,fig)
                    except Exception as exc: failed.append(name+'：'+type(exc).__name__)
                pack=io.BytesIO()
                with zipfile.ZipFile(pack,'w',zipfile.ZIP_DEFLATED) as archive:
                    for typ,r in results.items():
                        ct=top_compact_table(r['ta']['detail'],phases,windows,r['ta']['summary'],r['g'])
                        archive.writestr(typ+' 面漆異常統計.html',top_compact_html(ct,typ+'｜各面漆色號異常統計',standalone=True))
                    for name,fig in report_figs.items():
                        if name in pngs: archive.writestr(name+'.png',pngs[name])
                        archive.writestr(name+'.html',chart_html(fig,name))
                ppt=None
                try: ppt=management_ppt(settings,word_figs,pngs,results,include_trends)
                except Exception as exc: failed.append('PPT：'+str(exc))
                st.session_state['v26_exports']=(signature,excel_bytes(tables),word_bytes_v25(sections,word_figs,settings,pngs),pack.getvalue(),failed,ppt)
        saved=st.session_state.get('v26_exports')
        if saved and saved[0]==signature:
            if len(saved)>5 and saved[5]: st.download_button('下載PPT簡報',saved[5],'43CP_PVF_改善成效.pptx',mime='application/vnd.openxmlformats-officedocument.presentationml.presentation')
            if saved[4]: st.warning('部分PNG無法輸出：'+'；'.join(saved[4])+'；仍提供HTML。')
            st.download_button('下載Word報告',saved[2],'43CP_PVF_改善成效報告.docx',mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
            st.download_button('下載Excel報告',saved[1],'43CP_PVF_改善成效分析.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            st.download_button('下載分析圖表 PNG／HTML',saved[3],'43CP_PVF_Charts.zip',mime='application/zip')

if __name__=='__main__': main()
