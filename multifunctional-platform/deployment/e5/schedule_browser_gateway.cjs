/* Test transport. Only GETs from one synthetic owner session may reach the compiled controller. */
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const fixture=process.argv[2];
const token=require('node:crypto').randomBytes(32).toString('hex');
const original=Module.prototype.require;
const decorator=()=>()=>{};
Module.prototype.require=function(name) {
  if (name==='@nestjs/common') return {Controller:decorator,Get:decorator,Put:decorator,Post:decorator,
    Body:decorator,HttpCode:decorator,Param:decorator,Req:decorator,HttpException:class extends Error {
      constructor(body,status){super(body.code);this.status=status;}
    }};
  return original.call(this,name);
};
const controller=new (require(path.join(fixture,'controller.cjs')).EditorialController)();
Module.prototype.require=original;
const profile=process.argv[3] || 'recipes';
if (!['recipes','finance'].includes(profile)) throw Error('Unknown fixture profile');
const id=profile+'-template', prefix='/api/editorial/profile-instances';
const server=http.createServer(async (req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1:14007');
  if(req.method!=='GET'){res.writeHead(405).end();return;}
  if(url.pathname==='/'){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8',
    'Set-Cookie':'auth='+token+'; HttpOnly; SameSite=Strict; Path=/'}).end('<meta charset=utf-8><div id=root></div><script src=/panel.js></script>');return;}
  if(url.pathname==='/panel.js'){res.writeHead(200,{'Content-Type':'application/javascript'}).end(fs.readFileSync(path.join(fixture,'panel.js')));return;}
  if(req.headers.cookie!=='auth='+token){res.writeHead(403).end();return;}
  const user={headers:req.headers,cookies:{auth:token},user:{id:process.env.EDITORIAL_OWNER_USER_ID,activated:true},
    org:{id:process.env.EDITORIAL_OWNER_ORGANIZATION_ID,users:[{role:'SUPERADMIN',disabled:false}]},query:Object.fromEntries(url.searchParams)};
  const routes=new Map([[prefix,()=>controller.profileInstances(user)],
    ['/api/editorial/profile-target-bindings',()=>controller.profileTargetBindings(user)],
    [prefix+'/'+id,()=>controller.profileInstance(user,id)],
    [prefix+'/'+id+'/activation',()=>controller.profileActivation(user,id)],
    ...(profile==='finance' ? [[prefix+'/'+id+'/finance-digest',()=>controller.financeDigest(user,id)]] : ['reserve','slot'].map(kind=>[prefix+'/'+id+'/recipe-schedule/'+kind,()=>controller.recipeSchedule(user,id,kind)]))]);
  const route=routes.get(url.pathname);
  if(!route){res.writeHead(404).end();return;}
  try{const data=await route();res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify(data));}
  catch(err){if(!res.headersSent)res.writeHead(err.status||503,{'Content-Type':'application/json'});res.end(JSON.stringify({code:err.message}));}
});
server.listen(14007,'127.0.0.1');
