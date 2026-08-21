from __future__ import annotations
import re
from typing import Any

ROLE_PROFILES: dict[str, dict[str, Any]] = {
 "fast":{"label":"UI BRAIN","icon":"⚡","accent":"cyan","purpose":"Windows, fare/klavye, kısa UI kararları ve hızlı sınıflandırma","does":["Uygulama/pencere kontrolü","Kısa UI kararları","Yerel masaüstü görevleri"],"does_not":["Büyük kod üretimi","Derin mimari planlama","Görüntü modelinin yerini alma"],"sla_seconds":8},
 "smart":{"label":"SMART BRAIN","icon":"🧠","accent":"violet","purpose":"Planlama, zor problem çözme ve alternatif üretme","does":["Çok adımlı planlama","Kök neden analizi","Alternatif çözüm üretimi"],"does_not":["Fareyi doğrudan sürme","Kod uzmanının yerini alma","Her küçük görevde devreye girme"],"sla_seconds":20},
 "code":{"label":"CODE BRAIN","icon":"💻","accent":"amber","purpose":"Kod yazma, debug, refactor ve self-improvement candidate üretimi","does":["Kod üretimi","Debug/refactor","Test ve patch önerisi"],"does_not":["Windows penceresi yönetme","Fare/klavye sürme","Görsel ekran kararları"],"sla_seconds":30},
 "vision":{"label":"VISION BRAIN","icon":"👁","accent":"green","purpose":"Ekran görüntüsü, oyun/canvas ve UIA'nın okuyamadığı görseller","does":["Screenshot analizi","Görsel UI kanıtı","Canvas/oyun ekranı okuma"],"does_not":["Kod yazma","Kalıcı sistem değişikliği","Tek başına completed kararı"],"sla_seconds":15},
 "reviewer":{"label":"REVIEWER BRAIN","icon":"⚖","accent":"rose","purpose":"İşi yapan ajandan bağımsız son kalite ve tamamlanma denetimi","does":["Kanıt denetimi","Approve/revise kararı","Sahte completed engeli"],"does_not":["Görevi uygulama","Fare/klavye kullanma","Candidate kodu canlıya alma"],"sla_seconds":12},
}

def _billions(text:str):
 m=re.search(r"(?<!\d)(\d+(?:\.\d+)?)\s*[bB](?![A-Za-z])",str(text or ""));
 if not m:return None
 try:return float(m.group(1))
 except:return None

def _weight(info):
 p=_billions(info.get("parameter_size","")) or _billions(info.get("name",""))
 if p is not None:return p
 try:size=int(info.get("size",0) or 0)
 except:size=0
 return max(.1,size/1024**3) if size else 9999.

def compatibility_score(role:str,info:dict[str,Any])->int:
 role=str(role or "fast").lower(); name=str(info.get("name","")).lower(); family=str(info.get("family","")).lower(); text=f"{name} {family}"; w=_weight(info)
 coder=any(x in text for x in ("coder","codestral","starcoder","deepseek-coder"))
 vision=any(x in text for x in ("vision","llava","minicpm-v","qwen2-vl","qwen2.5-vl","qwen3-vl","moondream","bakllava","gemma3"))
 general=any(x in text for x in ("qwen","llama","gemma","mistral","phi","deepseek","command-r"))
 if role=="vision": return max(0,min(100,(90 if vision else 5)+(5 if "gemma3" in text else 0)))
 if role=="code": return max(0,min(100,(92 if coder else (55 if general else 35))+(5 if 4<=w<=16 else 0)-(15 if vision and not coder else 0)))
 if role=="fast": return max(0,min(100,(76 if general else 50)-(45 if coder else 0)-(30 if vision else 0)+(20 if w<=5 else 8 if w<=9 else -25 if w>=14 else 0)))
 if role=="smart": return max(0,min(100,(75 if general else 50)-(30 if coder else 0)-(18 if vision else 0)+(18 if 6<=w<=16 else -12 if w<3 or w>32 else 0)))
 if role=="reviewer": return max(0,min(100,(78 if general else 50)-(35 if coder else 0)-(18 if vision else 0)+(15 if 3<=w<=10 else -15 if w>16 else 0)))
 return 50

def compatible_models(role,installed):
 rows=[]
 for info in installed or []:
  row=dict(info); row["compatibility"]=compatibility_score(role,row); rows.append(row)
 rows.sort(key=lambda x:(-int(x.get("compatibility",0)),_weight(x),str(x.get("name","")).lower())); return rows

def recommended_assignments(installed,configured=None):
 configured=dict(configured or {}); out={}; used=set()
 for role in ("fast","smart","code","vision","reviewer"):
  rows=compatible_models(role,installed); current=configured.get(role,""); cr=next((x for x in rows if x.get("name")==current),None)
  if cr and int(cr.get("compatibility",0))>=60: out[role]=current; used.add(current); continue
  pick=next((x for x in rows if int(x.get("compatibility",0))>=60 and (role in {"vision","code"} or x.get("name") not in used)),None) or (rows[0] if rows else None)
  if pick: out[role]=str(pick.get("name") or ""); used.add(out[role])
 return out

def role_status(installed,configured,routes):
 out={}
 for role,profile in ROLE_PROFILES.items():
  model=str(routes.get(role) or configured.get(role) or ""); info=next((x for x in installed if x.get("name")==model),{"name":model})
  out[role]={**profile,"route":role,"model":model,"configured_model":str(configured.get(role) or ""),"compatibility":compatibility_score(role,info) if model else 0,"compatible_models":compatible_models(role,installed)}
 return out
