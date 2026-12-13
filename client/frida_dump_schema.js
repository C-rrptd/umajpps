/**
 * Dumps the msgpack response schema from the running client via GameAssembly.dll's il2cpp_* exports.
 * Seeds: every class whose full name contains "Response", plus Gallop.*Request classes (what the client sends). Then follows field types (skipping System and UnityEngine types).
 * Sends {fullName: [[fieldName, fieldTypeName], ...]} to client/dump_game.py schema in chunks.
 */
"use strict";

const mod = Process.getModuleByName("GameAssembly.dll");
const fn = (name, ret, args) => {
    const p = mod.findExportByName(name);
    if (!p) throw new Error("Missing export: " + name);
    return new NativeFunction(p, ret, args);
};

const domainGet = fn("il2cpp_domain_get", "pointer", []);
const threadAttach = fn("il2cpp_thread_attach", "pointer", ["pointer"]);
const getAsms = fn("il2cpp_domain_get_assemblies", "pointer", ["pointer", "pointer"]);
const asmImg = fn("il2cpp_assembly_get_image", "pointer", ["pointer"]);
const imgCount = fn("il2cpp_image_get_class_count", "uint32", ["pointer"]);
const imgClass = fn("il2cpp_image_get_class", "pointer", ["pointer", "uint32"]);
const clsName = fn("il2cpp_class_get_name", "pointer", ["pointer"]);
const clsNs = fn("il2cpp_class_get_namespace", "pointer", ["pointer"]);
const clsDecl = fn("il2cpp_class_get_declaring_type", "pointer", ["pointer"]);
const clsFields = fn("il2cpp_class_get_fields", "pointer", ["pointer", "pointer"]);
const fldName = fn("il2cpp_field_get_name", "pointer", ["pointer"]);
const fldType = fn("il2cpp_field_get_type", "pointer", ["pointer"]);
const fldFlags = fn("il2cpp_field_get_flags", "int", ["pointer"]);
const typeName = fn("il2cpp_type_get_name", "pointer", ["pointer"]);

const FIELD_STATIC = 0x10;
const SKIP_PREFIX = ["System.", "UnityEngine.", "Unity."];

function fullName(k) {
    const parts = [];
    let c = k;
    for (let guard = 0; guard < 8 && !c.isNull(); guard++) {
        parts.unshift(clsName(c).readUtf8String());
        const d = clsDecl(c);
        if (d.isNull()) {
            const ns = clsNs(c).readUtf8String();
            if (ns) parts.unshift(ns);
            break;
        }
        c = d;
    }
    return parts.join(".");
}

function instanceFields(k) {
    const out = [];
    const iter = Memory.alloc(Process.pointerSize);
    iter.writePointer(NULL);
    for (let i = 0; i < 4096; i++) {
        const f = clsFields(k, iter);
        if (f.isNull()) break;
        if (fldFlags(f) & FIELD_STATIC) continue;
        out.push([fldName(f).readUtf8String(), typeName(fldType(f)).readUtf8String()]);
    }
    return out;
}

function run() {
    const dom = domainGet();
    threadAttach(dom);

    const nAsm = Memory.alloc(8);
    const asms = getAsms(dom, nAsm);
    const n = nAsm.readU64().valueOf();

    const byName = new Map();
    for (let a = 0; a < n; a++) {
        const img = asmImg(asms.add(a * Process.pointerSize).readPointer());
        const cc = imgCount(img);
        for (let c = 0; c < cc; c++) {
            const k = imgClass(img, c);
            byName.set(fullName(k), k);
        }
    }
    send({ t: "log", m: "classes indexed: " + byName.size });

    const queue = [];
    for (const name of byName.keys()) if (name.indexOf("Response") >= 0 || (name.indexOf("Request") >= 0 && name.startsWith("Gallop."))) queue.push(name);
    send({ t: "log", m: "response/request seeds: " + queue.length });

    const seen = new Set(queue);
    const out = {};
    while (queue.length) {
        const name = queue.pop();
        const k = byName.get(name);
        if (!k) continue;
        const fields = instanceFields(k);
        out[name] = fields;
        for (const [, t] of fields) {
            for (const tok of t.match(/[A-Za-z0-9_.`+]+/g) || []) {
                if (seen.has(tok) || SKIP_PREFIX.some(p => tok.startsWith(p))) continue;
                if (byName.has(tok)) { seen.add(tok); queue.push(tok); }
            }
        }
    }

    // sanity check: schema keys should equal msgpack keys, tutorial_step was seen in a real payload
    const hit = Object.keys(out).find(c => out[c].some(f => f[0] === "tutorial_step"));
    send({ t: "log", m: "self-check, class with field tutorial_step: " + (hit || "NOT FOUND") });

    const names = Object.keys(out);
    for (let i = 0; i < names.length; i += 200) {
        const chunk = {};
        for (const nm of names.slice(i, i + 200)) chunk[nm] = out[nm];
        send({ t: "classes", data: chunk });
    }
    send({ t: "done", n: names.length });
}

try { run(); } catch (e) { send({ t: "log", m: "FAILED: " + e + "\n" + e.stack }); send({ t: "done", n: 0 }); }
