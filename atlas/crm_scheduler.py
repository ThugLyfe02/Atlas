"""Opt-in local scheduler; bounded execution, no network access."""
import argparse
import json
import time
from .core import Kernel
from .crm import CRM
from .economy import Economy
from .institution import Institution
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="state/atlas.db")
    p.add_argument("--interval",type=int,default=60)
    p.add_argument("--ticks",type=int,default=1)
    a=p.parse_args()
    if not 1<=a.interval<=3600 or not 1<=a.ticks<=10000: p.error("bounded interval and ticks required")
    k=Kernel(a.db); c=CRM(k); economy=Economy(k); institution=Institution(k)
    for i in range(a.ticks):
        result=c.tick("crm-scheduler")
        er=economy.tick("crm-scheduler")
        ir=institution.tick("crm-scheduler")
        print(json.dumps({"crm":result,"economy":er,"institution":ir}),flush=True)
        if result["status"]=="disabled" and ir["status"]=="disabled": break
        if i+1<a.ticks: time.sleep(a.interval)
if __name__=="__main__": main()
