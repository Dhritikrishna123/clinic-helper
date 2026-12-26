"use client";

import {useCallback, useEffect, useRef, useState} from "react";
import {ArrowRight, Building2, Check, Cross, LockKeyhole, LogOut, ShieldCheck} from "lucide-react";
import messages from "../../messages/en.json";
import type {ContextResponse, BranchProjection} from "../../lib/api/generated/types";
import {ScopeController} from "../../lib/api/scope";

const t=messages.shell;

type Status = "loading"|"guest"|"error"|"ready"|"locked";

export default function Desk() {
  const [status,setStatus] = useState<Status>("loading");
  const [ctx,setContext] = useState<ContextResponse|null>(null);
  const guard = useRef(new ScopeController<ContextResponse>());
  const channel = useRef<BroadcastChannel|null>(null);
  const busy = useRef(false);
  const clear = useCallback((next:Status)=>{
    guard.current.clearAll();
    setContext(null);
    setStatus(next);
  },[]);
  const request = useCallback(async (path="context", current?:ContextResponse, target?:BranchProjection)=>{
    if(current) {
      busy.current=true;
      clear("loading");
    } else if(busy.current) return;
    const scope=guard.current;
    const {signal,capturedVersion}=scope.beginRequest();
    try {
      const res=await fetch("/api/v1/"+path,{
        method:current?"POST":"GET",signal,cache:"no-store",
        headers:current?{"X-CSRF-Token":current.csrfToken,"Content-Type":"application/json"}:{},
        body:target?JSON.stringify({orgId:target.orgId,branchId:target.branchId}):undefined
      });
      if(signal.aborted) return;
      if(res.status===401 || (res.ok && path==="auth/logout")){
        clear("guest");
        if(current) channel.current?.postMessage("reload");
        return;
      }
      if(!res.ok) throw Error();
      const data:ContextResponse=await res.json();
      if(signal.aborted || !scope.applyResponse(capturedVersion,"context",data)) return;
      scope.switchScope(data.activeOrgId,data.activeBranchId,data.scopeVersion);
      setContext(data);
      setStatus("ready");
      if(current) channel.current?.postMessage("reload");
    } catch {
      if(!signal.aborted) clear("error");
    } finally {
      if(current) busy.current=false;
    }
  },[clear]);
  useEffect(()=>{
    const bus=new BroadcastChannel("clinic-session");
    channel.current=bus;
    const refresh=()=>{ if(!busy.current) {clear("loading");void request();} };
    bus.onmessage=(event)=>event.data==="lock"?clear("locked"):refresh();
    const resume=(event:PageTransitionEvent)=>{if(event.persisted) refresh()};
    window.addEventListener("pageshow",resume);
    const pending=setTimeout(()=>void request(),0);
    const controller=guard.current;
    return ()=>{clearTimeout(pending);bus.close();controller.clearAll();window.removeEventListener("pageshow",resume)};
  },[clear,request]);
  const latest=useRef<ContextResponse|null>(null);
  useEffect(()=>{latest.current=ctx},[ctx]);
  const lock=useCallback(()=>{
    const ctx=latest.current;
    if(!ctx) return;
    void fetch("/api/v1/auth/logout", {method:"POST",headers:{"X-CSRF-Token":ctx.csrfToken},keepalive:true}).catch(()=>{});
    clear("locked");
    channel.current?.postMessage("lock");
  },[clear]);
  useEffect(()=>{
    if(status!=="ready") return;
    let timer:ReturnType<typeof setTimeout>;
    const reset=()=>{clearTimeout(timer);timer=setTimeout(lock,120000)};
    reset();
    const interval=setInterval(()=>void request(),30000);
    window.addEventListener("pointerdown",reset);
    window.addEventListener("keydown",reset);
    return ()=>{clearTimeout(timer);clearInterval(interval);window.removeEventListener("pointerdown",reset);window.removeEventListener("keydown",reset)};
  },[lock,request,status]);
  const active=ctx?.availableBranches.find(b=>b.branchId===ctx.activeBranchId);
  const locked=status==="locked";
  return <main>
    <article>
      <aside aria-hidden="true"><div className="landscape"/></aside>
      <section aria-live="polite">
        <div className="logo"><span><Cross size={24} strokeWidth={3}/></span>{t.brand}</div>
        {status==="loading" && <p>{t.loading}</p>}
        {(status==="guest" || locked) && <>
          <h1>{locked?t.locked:t.title}</h1><p>{locked?t.unlock:t.intro}</p>
          <form method="get" action="/api/v1/auth/login"><input type="hidden" name="realm" value="clinic"/><button className="primary" type="submit">{t.login}<ArrowRight size={20}/></button></form>
          <small><ShieldCheck size={18}/>{t.security}</small>
        </>}
        {status==="error" && <><h1>{t.error}</h1><p>{t.offline}</p><button className="primary" onClick={()=>void request()}>{t.retry}</button></>}
        {ctx && <>
          <h1>{ctx.availableBranches.length ? (active?t.active:t.choose):t.empty}</h1>
          {!ctx.availableBranches.length && <p>{t.help}</p>}
          <div className="branches">{ctx.availableBranches.map(b=>
            <button key={b.branchId} disabled={b===active} onClick={()=>void request("context/select",ctx,b)}>
              <Building2 size={21}/><span>{b.displayName}<small>{t.roles[b.role]}</small></span>
              {b===active?<Check/>:<ArrowRight/>}
            </button>)}</div>
          <footer><button onClick={lock}><LockKeyhole size={17}/>{t.lock}</button>
          <button onClick={()=>void request("auth/logout",ctx)}><LogOut size={17}/>{t.logout}</button></footer>
        </>}
      </section>
    </article>
  </main>
}
