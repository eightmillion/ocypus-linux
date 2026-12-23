// Native telemetry adapter for Ocypus Display 1.0.76.
// Missing or unreadable measurements are omitted, not synthesized.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');
const sys = '/sys';
const hwroot = sys + '/class/hwmon';
const drmroot = sys + '/class/drm';
function text(p) { try { return fs.readFileSync(p, 'utf8').trim(); } catch { return null; } }
function num(p) { const v = text(p); return v ? Number(v) : (v === '0' ? 0 : NaN); }
function dirs(p) { try { return fs.readdirSync(p).sort((a,b)=>a.localeCompare(b,undefined,{numeric:true})); } catch { return []; } }
function add(group, key, sensorname, value) {
    if (!(typeof value === 'string' ? value.length : Number.isFinite(value))) return;
    const list = group[key + '_list'] ??= [];
    list.push({sensorname, value, checked: list.length === 0});
}
function name(group, label, value) {
    if (!value) return;
    group.name = value;
    add(group, 'name', label, value);
}
function command(exe, args) {
    return new Promise(resolve => {
        try { execFile(exe,args,{timeout:2000,maxBuffer:1024*1024},(err,out)=>resolve(err?null:out.trim())); }
        catch { resolve(null); }
    });
}
async function read(p) { try { return (await fs.promises.readFile(p,'utf8')).trim(); } catch { return null; } }
async function number(p) { const v=await read(p); return v === null || v === '' ? NaN : Number(v); }
async function list(p) { try { return await fs.promises.readdir(p); } catch { return []; } }
const energies = new Map();
let cpuPrev, cached, cachedAt = 0;
const gpuNames = new Map();
let gpuSnapshot = {}, gpuTime = 0, gpuPending = false, gpuName = '';
async function pollGPU() {
    if (gpuPending) return;
    gpuPending = true;
    try {
        const candidates = [];
        for (const c of (await list(drmroot)).filter(s=>/^card\d+$/.test(s)).sort()) {
            const d = path.join(drmroot,c,'device');
            const vendor = await read(d+'/vendor');
            if (!['0x1002','0x10de','0x8086'].includes(vendor)) continue;
            // Do not read GPU sensors while runtime-suspended.
            const state = await read(d+'/power/runtime_status');
            const boot = await read(d+'/boot_vga');
            const real = await fs.promises.realpath(d).catch(()=>d);
            candidates.push({d,vendor,state,boot,pci:path.basename(real)});
        }
        // Prefer an active discrete GPU, then the boot GPU; don't wake a sleeping one.
        candidates.sort((a,b)=>Number(b.vendor!=='0x8086')-Number(a.vendor!=='0x8086') ||
            Number(b.boot==='1')-Number(a.boot==='1'));
        const card = candidates.find(c=>c.state==='active'||c.state===null);
        if (!card) {
            gpuSnapshot={}; return;
        }
        const {d,vendor,pci}=card;
        const label = {'0x1002':'AMD Radeon','0x10de':'NVIDIA GPU','0x8086':'Intel GPU'}[vendor];
        if (!gpuNames.has(pci)) {
            let model=await read(d+'/product_name');
            if (!model && /^[\da-f]{4}:[\da-f]{2}:[\da-f]{2}\.[0-7]$/i.test(pci)) {
                const desc=await command('lspci',['-mm','-s',pci]);
                const fields=desc?.match(/"([^"]*)"/g);
                if (fields?.length>=3) model=fields[2].slice(1,-1);
            }
            gpuNames.set(pci,model||label);
        }
        gpuName=gpuNames.get(pci);
        const g={}; name(g,'GPU',gpuName);
        if (vendor==='0x10de') {
            // Optional NVIDIA telemetry for an already active card.
            const out=await command('nvidia-smi',['-i',pci,'--query-gpu=name,temperature.gpu,utilization.gpu,power.draw,clocks.gr,fan.speed,memory.used,memory.total','--format=csv,noheader,nounits']);
            if(out) {
                const [n,t,u,p,c,f,used,total]=out.split(',').map(x=>x.trim());
                if(n) name(g,'GPU',n);
                add(g,'temperature','GPU Temperature',Number(t));
                add(g,'utilization','GPU Load',Number(u));
                add(g,'powerDraw','GPU Power',Number(p));
                add(g,'currentRefreshRate','GPU Clock',Number(c));
                // NVIDIA reports percent, not RPM; leave fanSpeed (RPM) unset.
                if (Number(total)>0) add(g,'graphicsMem','VRAM Usage',Number(used)/Number(total)*100);
            }
        } else {
            const hdirs=await list(d+'/hwmon');
            for(const hname of hdirs) {
                const h=path.join(d,'hwmon',hname);
                const files=await list(h);
                for(const f of files.filter(x=>/^temp\d+_input$/.test(x)).sort()) {
                    const label=await read(path.join(h,f.replace('_input','_label'))) || f.replace('_input','');
                    add(g,'temperature','GPU '+label,await number(path.join(h,f))/1000);
                }
                let power=await number(h+'/power1_average');
                if(!Number.isFinite(power))power=await number(h+'/power1_input');
                add(g,'powerDraw','GPU Power',power/1e6);
                add(g,'currentRefreshRate','GPU Clock',await number(h+'/freq1_input')/1e6);
                add(g,'fanSpeed','GPU Fan',await number(h+'/fan1_input'));
            }
            add(g,'utilization','GPU Load',await number(d+'/gpu_busy_percent'));
            if (!g.currentRefreshRate_list) add(g,'currentRefreshRate','GPU Clock',await number(d+'/gt_cur_freq_mhz'));
        }
        gpuSnapshot=g; gpuTime=Date.now();
    } catch { gpuSnapshot={}; }
    finally { gpuPending=false; }
}
function collect() {
    const now=Date.now();
    if(cached && now-cachedAt<500) return cached;
    const cpu={},board={},mem={},disk={};
    const fans=[];
    for(const dev of dirs(hwroot)) {
        const h=path.join(hwroot,dev),type=text(h+'/name')||'';
        // GPU readings are exclusively asynchronous in pollGPU.
        if(/^(amdgpu|i915|xe|nouveau|nvidia)/i.test(type)) continue;
        for(const f of dirs(h)) {
            if(/^temp\d+_input$/.test(f)) {
                const label=text(path.join(h,f.replace('_input','_label')))||f.replace('_input','');
                if(type==='coretemp' && /^Package/i.test(label)) add(cpu,'temperature',label,num(path.join(h,f))/1000);
                else if(/^(k10temp|zenpower|cpu_thermal|x86_pkg_temp)/i.test(type) && /^(Tdie|Tctl|temp1)/i.test(label)) add(cpu,'temperature',label,num(path.join(h,f))/1000);
                else if(/^nvme/i.test(type)) add(disk,'temperature',type+' '+label,num(path.join(h,f))/1000);
                else if(/^(nct|it87|asus|gigabyte|acpi)/i.test(type)) add(board,'temperature',type+' '+label,num(path.join(h,f))/1000);
            }
            if(/^fan\d+_input$/.test(f)) {
                const label=text(path.join(h,f.replace('_input','_label')))||type+' '+f.replace('_input','');
                const value=num(path.join(h,f));
                if(Number.isFinite(value)) fans.push({label,value});
            }
        }
    }
    // Prefer explicit CPU tachometer labels; otherwise expose selectable raw channels.
    fans.sort((a,b)=>Number(/cpu/i.test(b.label))-Number(/cpu/i.test(a.label)));
    for(const f of fans) {add(cpu,'fanSpeed',f.label,f.value);add(board,'fanSpeed',f.label,f.value);}
    const cpus=os.cpus();
    if(cpus.length) {
        name(cpu,'Processor',cpus[0].model);
        const idle=cpus.reduce((a,c)=>a+c.times.idle,0);
        const total=cpus.reduce((a,c)=>a+Object.values(c.times).reduce((x,y)=>x+y,0),0);
        if(cpuPrev && total>cpuPrev.total)
            add(cpu,'utilization','CPU Load',Math.min(100,Math.max(0,100*(1-(idle-cpuPrev.idle)/(total-cpuPrev.total)))));
        cpuPrev={total,idle};
        const clocks=cpus.map(c=>c.speed).filter(v=>v>0);
        if(clocks.length) add(cpu,'currentRefreshRate','Peak CPU Clock',Math.max(...clocks));
    }
    const tick=Number(process.hrtime.bigint()/1000000n);
    for(const dev of dirs(sys+'/class/powercap').filter(s=>/rapl:\d+$/.test(s))) {
        const p=path.join(sys,'class/powercap',dev);
        const label=text(p+'/name')||dev;
        if(!/^package/i.test(label)) continue;
        const energy=num(p+'/energy_uj');
        if(!Number.isFinite(energy)) continue;
        const prev=energies.get(dev);
        if(prev && tick>prev.tick) {
            let delta=energy-prev.energy;
            if(delta<0) delta+=num(p+'/max_energy_range_uj');
            if(delta>=0) add(cpu,'powerDraw',label,delta/(tick-prev.tick)/1000);
        }
        energies.set(dev,{energy,tick});
    }
    const available=Number((text('/proc/meminfo')||'').match(/MemAvailable:\s+(\d+)/)?.[1])*1024;
    const total=os.totalmem(),used=total-available;
    add(mem,'utilization','RAM Usage',used/total*100);
    add(mem,'usedMemory','RAM Used',used/2**30);
    add(mem,'freeMemory','RAM Available',available/2**30);
    add(mem,'size','RAM Capacity',total/2**30);
    try {
        const m=fs.statfsSync('/');
        const size=m.blocks*m.bsize, free=m.bavail*m.bsize,used=(m.blocks-m.bfree)*m.bsize;
        if(size>0) add(disk,'utilization','Root filesystem',100*used/size);
        add(disk,'size','Root Capacity',size/2**30);
        add(disk,'usedMemory','Root Used',used/2**30);
        add(disk,'freeMemory','Root Available',free/2**30);
    } catch {}
    pollGPU();
    const graphics=now-gpuTime<2500 ? gpuSnapshot : {};
    if(gpuName&&!graphics.name) name(graphics,'GPU',gpuName);
    cached={cpuLayout:cpu,graphics,memLayout:mem,mainBordLayout:board,fanLayout:board,diskLayout:disk};
    cachedAt=now;
    return cached;
}
module.exports={read:collect};
