from __future__ import annotations

import json
import time
from pathlib import Path


class GamePilot:
    """Bounded offline-first perception/action loop.

    User must explicitly enable Game Agent, allowlist the process and keep the
    target game focused. Each run has a finite tick limit and normal OS input.
    """
    def __init__(self,game,vision,llm,workspace: Path,tick_limit: int=25):
        self.game=game;self.vision=vision;self.llm=llm;self.workspace=Path(workspace);self.tick_limit=max(1,min(int(tick_limit),100))

    def run(self,goal: str,process: str,online: bool=False,ticks: int|None=None):
        self.game.start_session(process,online=online)
        n=min(int(ticks or self.tick_limit),self.tick_limit)
        log=[]
        for i in range(n):
            shot=self.workspace/f".game/frame_{i:03d}.png";shot.parent.mkdir(parents=True,exist_ok=True)
            self.vision.screenshot(shot)
            prompt=("Sen kontrollü Game Agent karar vericisisin. Yalnız normal giriş aksiyonlarından birini seç. "
                    "JSON: {\"action\":\"press|mouse|click|stop\",\"key\":\"w\",\"duration\":0.1,\"dx\":0,\"dy\":0,\"button\":\"left\",\"reason\":\"...\"}. "
                    f"HEDEF:{goal}")
            raw=self.llm.chat('vision',[{'role':'user','content':prompt}],json_mode=True,images=[str(shot)])
            d=self.llm.parse_json(raw);a=d.get('action','stop')
            if a=='stop':log.append(d);break
            if a=='press':self.game.press(str(d.get('key','')),float(d.get('duration',.08)))
            elif a=='mouse':self.game.move_mouse(int(d.get('dx',0)),int(d.get('dy',0)),float(d.get('duration',.1)))
            elif a=='click':self.game.click(str(d.get('button','left')))
            else:break
            log.append(d);time.sleep(.08)
        return log
