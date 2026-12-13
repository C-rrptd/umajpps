/**
 * Dumps classes, fields (with offsets), enums and methods (with RVAs) from the running client through GameAssembly.dll's il2cpp_* exports.
 * Output is read by client/dump_game.py cs. RVA = methodPointer - GameAssembly base: the number REA / Ghidra / IDA need to name functions.
 * Namespaces skipped by default: System, UnityEngine, Unity, Mono, Microsoft (set INCLUDE_ALL below to keep them).
 */
"use strict";

const INCLUDE_ALL = false;
const SKIP_PREFIX = ["System.", "UnityEngine.", "Unity.", "Mono.", "Microsoft."];
const FIELD_STATIC = 0x10, FIELD_LITERAL = 0x40, METHOD_STATIC = 0x10;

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
const clsParent = fn("il2cpp_class_get_parent", "pointer", ["pointer"]);
const clsIsEnum = fn("il2cpp_class_is_enum", "bool", ["pointer"]);
const clsFields = fn("il2cpp_class_get_fields", "pointer", ["pointer", "pointer"]);
const clsMethods = fn("il2cpp_class_get_methods", "pointer", ["pointer", "pointer"]);
const fldName = fn("il2cpp_field_get_name", "pointer", ["pointer"]);
const fldType = fn("il2cpp_field_get_type", "pointer", ["pointer"]);
const fldFlags = fn("il2cpp_field_get_flags", "int", ["pointer"]);
const fldOffset = fn("il2cpp_field_get_offset", "int", ["pointer"]);
const fldStaticGet = fn("il2cpp_field_static_get_value", "void", ["pointer", "pointer"]);
const metName = fn("il2cpp_method_get_name", "pointer", ["pointer"]);
const metRet = fn("il2cpp_method_get_return_type", "pointer", ["pointer"]);
const metParamCount = fn("il2cpp_method_get_param_count", "uint32", ["pointer"]);
const metParam = fn("il2cpp_method_get_param", "pointer", ["pointer", "uint32"]);
const metParamName = fn("il2cpp_method_get_param_name", "pointer", ["pointer", "uint32"]);
const metFlags = fn("il2cpp_method_get_flags", "uint32", ["pointer", "pointer"]);
const typeName = fn("il2cpp_type_get_name", "pointer", ["pointer"]);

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

function each(getter, k) {
    const out = [];
    const iter = Memory.alloc(Process.pointerSize);
    iter.writePointer(NULL);
    for (let i = 0; i < 8192; i++) {
        const x = getter(k, iter);
        if (x.isNull()) break;
        out.push(x);
    }
    return out;
}

function dumpClass(k, name) {
    const parent = clsParent(k);
    const isEnum = clsIsEnum(k);
    const rec = { name, parent: parent.isNull() ? "" : fullName(parent), enum: isEnum, fields: [], methods: [] };
    const buf = Memory.alloc(16);
    for (const f of each(clsFields, k)) {
        const flags = fldFlags(f);
        const entry = { n: fldName(f).readUtf8String(), t: typeName(fldType(f)).readUtf8String(), s: (flags & FIELD_STATIC) !== 0 };
        if (isEnum && (flags & FIELD_LITERAL)) {
            buf.writeS64(0);
            fldStaticGet(f, buf);
            entry.v = buf.readS32();  // shortcut: enums are read as int32; a long-based enum shows its low half
        } else if (!entry.s) {
            entry.o = fldOffset(f);
        }
        rec.fields.push(entry);
    }
    for (const m of each(clsMethods, k)) {
        const ptr = m.readPointer();  // MethodInfo.methodPointer is its first member
        const ps = [];
        for (let i = 0, n = metParamCount(m); i < n; i++) ps.push(typeName(metParam(m, i)).readUtf8String() + " " + metParamName(m, i).readUtf8String());
        rec.methods.push({
            n: metName(m).readUtf8String(), r: typeName(metRet(m)).readUtf8String(), p: ps,
            s: (metFlags(m, NULL) & METHOD_STATIC) !== 0, rva: ptr.isNull() ? 0 : ptr.sub(mod.base).toInt32(),
        });
    }
    return rec;
}

function run() {
    const dom = domainGet();
    threadAttach(dom);
    const nAsm = Memory.alloc(8);
    const asms = getAsms(dom, nAsm);
    const n = nAsm.readU64().valueOf();
    send({ t: "log", m: "GameAssembly base " + mod.base + ", assemblies " + n });

    let batch = [], total = 0;
    const flush = () => { if (batch.length) { send({ t: "classes", data: batch }); total += batch.length; batch = []; } };
    for (let a = 0; a < n; a++) {
        const img = asmImg(asms.add(a * Process.pointerSize).readPointer());
        for (let c = 0, cc = imgCount(img); c < cc; c++) {
            const k = imgClass(img, c);
            const name = fullName(k);
            if (!INCLUDE_ALL && SKIP_PREFIX.some(p => name.startsWith(p))) continue;
            try { batch.push(dumpClass(k, name)); } catch (e) { send({ t: "log", m: "skip " + name + ": " + e }); }
            if (batch.length >= 100) flush();
        }
    }
    flush();
    send({ t: "done", n: total, base: mod.base.toString() });
}

try { run(); } catch (e) { send({ t: "log", m: "FAILED: " + e + "\n" + e.stack }); send({ t: "done", n: 0, base: "0" }); }
