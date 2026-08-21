from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from turan.audit import AuditLog
from turan.backup import BackupManager
from turan.config import Settings
from turan.db import Database
from turan.game_agent import GameAgent
from turan.llm import FakeLLM
from turan.memory import MemoryStore
from turan.policy import Policy, SecurityError
from turan.repair import RepairManager
from turan.system_agent import SystemAgent
from turan.validators import WebValidator, VisualValidator, FunctionalValidator, QualityGate


VALID_HTML = '''<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="style.css"><title>Turan Tasks</title></head><body><header><h1>Turan Görev Merkezi</h1></header><main><section class="stats"><article class="card stat">Toplam <b id="total">0</b></article><article class="card stat">Bekleyen <b>0</b></article><article class="card stat">Devam Eden <b>0</b></article><article class="card stat">Tamamlanan <b>0</b></article></section><section class="card"><h2>Yeni görev</h2><input id="task-input" type="text" placeholder="Görev başlığı"><select id="priority"><option>Normal</option></select><button id="add-btn">Görev Ekle</button></section><section class="card"><input id="search" type="text" placeholder="Görev ara"><div id="empty">Henüz görev yok</div><ul id="task-list"></ul></section></main><script src="app.js"></script></body></html>'''
VALID_CSS = '''*{box-sizing:border-box}body{margin:0;background:#07131b;color:#eef;font-family:Arial;padding:24px}main{max-width:1100px;margin:auto}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.card{background:#10202b;border:1px solid #244;padding:16px;border-radius:12px;margin-bottom:12px}input,button,select{padding:10px;margin:4px}@media(max-width:700px){body{padding:12px}.stats{grid-template-columns:1fr 1fr}}'''
VALID_JS = '''const input=document.getElementById('task-input');const list=document.getElementById('task-list');const add=document.getElementById('add-btn');const search=document.getElementById('search');let tasks=JSON.parse(localStorage.getItem('tasks')||'[]');function save(){localStorage.setItem('tasks',JSON.stringify(tasks));}function render(){list.innerHTML='';tasks.filter(t=>t.title.toLowerCase().includes(search.value.toLowerCase())).forEach((t,i)=>{const li=document.createElement('li');li.textContent=t.title+' ';const del=document.createElement('button');del.textContent='Sil';del.addEventListener('click',()=>{tasks=tasks.filter((_,x)=>x!==i);save();render();});li.appendChild(del);list.appendChild(li);});document.getElementById('empty').style.display=tasks.length?'none':'block';document.getElementById('total').textContent=tasks.length;}add.addEventListener('click',()=>{const title=input.value.trim();if(!title)return;tasks.push({title,status:'Bekliyor',priority:'Normal'});save();input.value='';render();});search.addEventListener('input',render);render();'''
PROMPT = 'Profesyonel Türkçe görev takip web uygulaması oluştur. Görev ekleme, silme, durum değiştirme, öncelik, arama, localStorage, modern istatistik kartları ve responsive mobil tasarım olsun.'


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='turan_one_test_'))

    def web_project(self):
        p=self.tmp/'workspace'/'demo';p.mkdir(parents=True)
        (p/'index.html').write_text(VALID_HTML,encoding='utf-8')
        (p/'style.css').write_text(VALID_CSS,encoding='utf-8')
        (p/'app.js').write_text(VALID_JS,encoding='utf-8')
        return p

    def test_settings_and_policy(self):
        s=Settings(self.tmp/'home')
        self.assertTrue(s.workspace.exists())
        pol=Policy(s.workspace)
        self.assertTrue(str(pol.path('x/a.py')).startswith(str(s.workspace)))
        with self.assertRaises(SecurityError):pol.path('../escape.py')
        with self.assertRaises(SecurityError):Policy.public_http_url('http://127.0.0.1/private')

    def test_memory(self):
        db=Database(self.tmp/'db.sqlite');m=MemoryStore(db)
        m.remember('p','decision','Tema','Turkuaz koyu tema',['ui'],80)
        rows=m.recall('turkuaz tema','p')
        self.assertEqual(rows[0]['title'],'Tema')
        self.assertEqual(m.stats()['total'],1)

    def test_repair_routing(self):
        r=RepairManager()
        msg=r.arm(1,'validate_web','Responsive CSS (@media) eksik')
        self.assertIn('CSS',msg)
        self.assertIsNotNone(r.before(1,{'action':'write_file','path':'x/index.html'}))
        self.assertIsNone(r.before(1,{'action':'write_file','path':'x/style.css'}))
        r.success_write(1,'x/style.css')
        self.assertIsNone(r.before(1,{'action':'validate_web','path':'x'}))
        r.arm(2,'validate_web','app.js süslü parantez dengesi bozuk')
        self.assertIsNotNone(r.before(2,{'action':'write_file','path':'x/index.html'}))
        self.assertIsNone(r.before(2,{'action':'write_file','path':'x/app.js'}))

    def test_visual_redesign_dual_write(self):
        r=RepairManager();err='VISUAL VALIDATION FAIL çok az görünür içerik ve kart/panel yapısı yok'
        r.arm(3,'validate_visual',err);r.success_write(3,'x/index.html')
        msg=r.arm(3,'validate_visual',err);self.assertIn('FULL_VISUAL_REDESIGN',msg)
        r.success_write(3,'x/index.html');self.assertIsNotNone(r.before(3,{'action':'validate_visual'}))
        r.success_write(3,'x/style.css');self.assertIsNone(r.before(3,{'action':'validate_visual'}))

    def test_arama_is_not_ram(self):
        p=self.web_project();wv=WebValidator()
        result=wv.validate(p,'Proje ve görevlerde arama yapabilsin.')
        self.assertFalse(any('RAM göstergesi' in x for x in result['issues']))
        result2=wv.validate(p,'CPU ve RAM göstergesi olsun.')
        self.assertTrue(any('RAM göstergesi' in x for x in result2['issues']))

    def test_validators_quality(self):
        p=self.web_project();w=WebValidator();v=VisualValidator(llm=None);f=FunctionalValidator();q=QualityGate(w,v,f,threshold=90)
        wr=w.validate(p,PROMPT);self.assertTrue(wr['pass'],wr)
        vr=v.validate(p,PROMPT);self.assertTrue(vr['pass'],vr)
        fr=f.validate(p,PROMPT);self.assertTrue(fr['pass'],fr)
        qr=q.validate(p,PROMPT);self.assertTrue(qr['pass'],qr)
        self.assertGreaterEqual(qr['score'],90)

    def test_backup(self):
        home=self.tmp/'home';(home/'turan').mkdir(parents=True);(home/'config').mkdir();(home/'memory').mkdir();(home/'turan'/'x.py').write_text('x=1')
        out=BackupManager(home).snapshot('test');self.assertTrue(out.exists())

    def test_dangerous_agents_default_off(self):
        with self.assertRaises(RuntimeError):SystemAgent(enabled=False).start_app('x')
        with self.assertRaises(RuntimeError):GameAgent(enabled=False).start_session('game.exe')

    def test_nested_src_web_root(self):
        root=self.tmp/'workspace'/'nested';src=root/'src';src.mkdir(parents=True)
        (src/'index.html').write_text(VALID_HTML,encoding='utf-8');(src/'style.css').write_text(VALID_CSS,encoding='utf-8');(src/'app.js').write_text(VALID_JS,encoding='utf-8')
        result=WebValidator().validate(root,PROMPT)
        self.assertTrue(result['pass'],result)
        self.assertTrue(result['root'].replace('\\','/').endswith('/nested/src'))

    def test_stylesheet_link_repair_routes_html(self):
        r=RepairManager();msg=r.arm(8,'validate_web','index.html style.css bağlantısı eksik')
        self.assertIn('HTML',msg)
        self.assertIsNotNone(r.before(8,{'action':'write_file','path':'x/style.css'}))
        self.assertIsNone(r.before(8,{'action':'write_file','path':'x/index.html'}))

    def test_read_limit_then_write(self):
        r=RepairManager(max_reads=2);r.arm(9,'validate_web','Responsive CSS (@media) eksik')
        self.assertIsNone(r.before(9,{'action':'read_file','path':'x/style.css'}))
        self.assertIsNone(r.before(9,{'action':'read_file','path':'x/index.html'}))
        self.assertIsNotNone(r.before(9,{'action':'read_file','path':'x/app.js'}))

    def test_duplicate_message(self):
        r=RepairManager();msg=r.duplicate(10,{'action':'write_file','path':'x/a.css','content':'same'})
        self.assertIn('DUPLICATE_REPAIR',msg)


if __name__=='__main__':unittest.main()
