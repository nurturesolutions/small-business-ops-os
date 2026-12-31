const MAX_BODY = 4096;
const enc = new TextEncoder();
const api = new Map([
  ['/api/session', 'GET'], ['/api/cases', 'GET'], ['/api/audit', 'GET'],
  ['/api/referrals', 'POST'], ['/api/voice/dograh', 'POST'], ['/api/admin/overview', 'GET'],
]);

function error(status, message, headers = {}) {
  return Response.json({detail:message}, {status,headers:{'Cache-Control':'no-store',...headers}});
}
async function readBounded(request) {
  if (Number(request.headers.get('content-length')) > MAX_BODY) return null;
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader(); const data = new Uint8Array(MAX_BODY); let length = 0;
  try {
    while (true) {
      const {done,value} = await reader.read(); if(done) break;
      if (length + value.length > MAX_BODY) { await reader.cancel(); return null; }
      data.set(value,length); length += value.length;
    }
    return data.subarray(0,length);
  } finally { reader.releaseLock(); }
}
async function sameSecret(a,b) {
  if (!a || !b || a.length > 256 || b.length < 16 || b.length > 256) return false;
  const [x,y]=await Promise.all([crypto.subtle.digest('SHA-256',enc.encode(a)),crypto.subtle.digest('SHA-256',enc.encode(b))]);
  const left=new Uint8Array(x),right=new Uint8Array(y);let diff=0;
  for(let i=0;i<left.length;i++) diff|=left[i]^right[i];
  return diff===0;
}
async function validVoice(request,env,body) {
  const timestamp=request.headers.get('x-nurture-timestamp')||'';
  const signature=request.headers.get('x-nurture-signature')||'';
  if (!/^\d{10}$/.test(timestamp) || Math.abs(Date.now()/1000-Number(timestamp))>300 || !/^sha256=[0-9a-f]{64}$/.test(signature)) return false;
  const raw=Uint8Array.from(signature.slice(7).match(/../g),x=>parseInt(x,16));
  const prefix=enc.encode(timestamp+'.'); const data=new Uint8Array(prefix.length+body.length);data.set(prefix);data.set(body,prefix.length);
  const key=await crypto.subtle.importKey('raw',enc.encode(env.NURTURE_VOICE_SIGNING_KEY),{name:'HMAC',hash:'SHA-256'},false,['verify']);
  return crypto.subtle.verify('HMAC',key,raw,data);
}

export default {
  async fetch(request,env) {
    const url=new URL(request.url); const path=url.pathname;
    if(path==='/healthz' && request.method==='GET') return Response.json({status:'ok',mode:'synthetic-only',service:'gateway'});
    const expected=api.get(path)||(/^\/api\/cases\/[1-9][0-9]{0,14}\/decision$/.test(path)?'POST':null);
    if(!expected) return error(404,'Not found');
    if(request.method!==expected) return error(405,'Method not allowed',{Allow:expected});
    if(url.search) return error(400,'Query parameters are not supported');
    const voice=path==='/api/voice/dograh';
    const admin=path==='/api/admin/overview';
    let role=voice?'voice':admin?'admin':'staff';
    try {
      // Limit unauthenticated probes before any backend invocation. Per-location, not a global budget.
      const ip=request.headers.get('CF-Connecting-IP')||'unknown';
      if(!(await env.PER_IP.limit({key:ip})).success) return error(429,'Too many requests',{'Retry-After':'60'});
      let body;
      if(expected==='POST') {
        if(!/^application\/json(?:;|$)/i.test(request.headers.get('content-type')||'') || request.headers.has('content-encoding')) return error(415,'JSON body required');
        body=await readBounded(request);if(body===null) return error(413,'Request too large');
      }
      const keys=[env.NURTURE_DEMO_KEY,env.NURTURE_VOICE_SIGNING_KEY,env.NURTURE_ADMIN_KEY].filter(Boolean);
      if(!env.NURTURE_DEMO_KEY || keys.some(key=>typeof key!=='string'||key.length<16||key.length>256)||new Set(keys).size!==keys.length) return error(503,'Demo credentials disabled or misconfigured');
      if(voice) {
        if(!env.NURTURE_VOICE_SIGNING_KEY) return error(503,'Voice intake disabled');
        if(!await validVoice(request,env,body)) return error(401,'Unauthorized');
      } else {
        if(admin&&!env.NURTURE_ADMIN_KEY) return error(503,'Admin access disabled');
        const header=request.headers.get('authorization')||'';
        if(!header.toLowerCase().startsWith('bearer ')) return error(401,'Unauthorized');
        const token=header.slice(7);
        if(path==='/api/session' && await sameSecret(token,env.NURTURE_ADMIN_KEY)) role='admin';
        else if(!await sameSecret(token,admin?env.NURTURE_ADMIN_KEY:env.NURTURE_DEMO_KEY)) return error(401,'Unauthorized');
      }
      const {success}=await env.PER_ROLE.limit({key:role,delta:expected==='POST'?3:1});
      if(!success) return error(429,'Request budget temporarily exhausted',{'Retry-After':'60'});
      // No arbitrary URL, paid APIs, retries, or fallback origin. Backend repeats authorization.
      const headers=new Headers();
      for(const name of ['authorization','content-type','x-nurture-timestamp','x-nurture-signature']) { const value=request.headers.get(name); if(value)headers.set(name,value); }
      const upstream=await env.API.fetch(new Request('https://internal.invalid'+path,{method:expected,headers,...(body?{body}:{})}));
      const outgoing=new Headers(upstream.headers);outgoing.set('Cache-Control','no-store');outgoing.set('X-Content-Type-Options','nosniff');
      return new Response(upstream.body,{status:upstream.status,headers:outgoing});
    } catch { return error(503,'Service unavailable; no fallback origin'); }
  }
};
