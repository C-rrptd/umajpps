'use strict';
// UmaPS: write dump.cs (classes, fields, methods with RVAs) through the game's own il2cpp_* exports.
// Needs neither global-metadata.dat nor an unpacked image. start_private_server.ps1 loads it beside frida_connect.js
// and replaces C:\\Users\\C_rrptd\\.gemini\\antigravity\\scratch\\umamusume-private-server\\data\\il2cpp_dump with data\il2cpp_dump.
const OUT_DIR = "C:\\Users\\C_rrptd\\.gemini\\antigravity\\scratch\\umamusume-private-server\\data\\il2cpp_dump";
const MODULE = "GameAssembly.dll";
const log = (m) => console.log("[il2cpp-dump] " + m);

// Packed code is ~8 bits/byte; once the game unpacks it, a sample from the biggest executable range falls under 7.
function unpacked(mod) {
    const r = mod.enumerateRanges('r-x').sort((a, b) => b.size - a.size)[0];
    if (!r) return false;
    const buf = new Uint8Array(r.base.add(Math.floor(r.size / 2)).readByteArray(262144));
    const c = new Array(256).fill(0);
    for (const b of buf) c[b]++;
    let e = 0;
    for (const n of c) if (n) { const p = n / buf.length; e -= p * Math.log2(p); }
    return e < 7.0;
}

const ACCESS = {1: "private", 2: "private protected", 3: "internal", 4: "protected", 5: "protected internal", 6: "public"};

function dump(mod) {
    const E = (n, ret, args) => new NativeFunction(mod.getExportByName(n), ret, args);
    const domain = E("il2cpp_domain_get", "pointer", [])();
    try { E("il2cpp_thread_attach", "pointer", ["pointer"])(domain); } catch (e) { /* already attached */ }
    const assemblies = E("il2cpp_domain_get_assemblies", "pointer", ["pointer", "pointer"]);
    const asmImage = E("il2cpp_assembly_get_image", "pointer", ["pointer"]);
    const imgName = E("il2cpp_image_get_name", "pointer", ["pointer"]);
    const imgCount = E("il2cpp_image_get_class_count", "size_t", ["pointer"]);
    const imgClass = E("il2cpp_image_get_class", "pointer", ["pointer", "size_t"]);
    const clsName = E("il2cpp_class_get_name", "pointer", ["pointer"]);
    const clsNs = E("il2cpp_class_get_namespace", "pointer", ["pointer"]);
    const clsParent = E("il2cpp_class_get_parent", "pointer", ["pointer"]);
    const clsFlags = E("il2cpp_class_get_flags", "int", ["pointer"]);
    const clsEnum = E("il2cpp_class_is_enum", "bool", ["pointer"]);
    const clsValue = E("il2cpp_class_is_valuetype", "bool", ["pointer"]);
    const clsFields = E("il2cpp_class_get_fields", "pointer", ["pointer", "pointer"]);
    const clsMethods = E("il2cpp_class_get_methods", "pointer", ["pointer", "pointer"]);
    const fName = E("il2cpp_field_get_name", "pointer", ["pointer"]);
    const fType = E("il2cpp_field_get_type", "pointer", ["pointer"]);
    const fOffset = E("il2cpp_field_get_offset", "int", ["pointer"]);
    const fFlags = E("il2cpp_field_get_flags", "int", ["pointer"]);
    const typeName = E("il2cpp_type_get_name", "pointer", ["pointer"]);
    const mName = E("il2cpp_method_get_name", "pointer", ["pointer"]);
    const mFlags = E("il2cpp_method_get_flags", "uint32", ["pointer", "pointer"]);
    const mRet = E("il2cpp_method_get_return_type", "pointer", ["pointer"]);
    const mParams = E("il2cpp_method_get_param_count", "uint32", ["pointer"]);
    const mParam = E("il2cpp_method_get_param", "pointer", ["pointer", "uint32"]);
    const mParamName = E("il2cpp_method_get_param_name", "pointer", ["pointer", "uint32"]);

    const s = (p) => (p.isNull() ? "?" : p.readUtf8String());
    const iter = Memory.alloc(Process.pointerSize);
    const out = new File(OUT_DIR + "\\dump.cs", "w");
    const count = Memory.alloc(Process.pointerSize);
    const list = assemblies(domain, count);
    const n = count.readUInt();
    log("base " + mod.base + ", " + n + " assemblies");
    out.write("// GameAssembly.dll base " + mod.base + "; RVA = address - base\n");
    let classes = 0;
    for (let a = 0; a < n; a++) {
        const img = asmImage(list.add(a * Process.pointerSize).readPointer());
        const total = imgCount(img).valueOf();
        out.write("\n// ===== Image: " + s(imgName(img)) + " (" + total + " classes)\n");
        for (let i = 0; i < total; i++) {
            try {
                const k = imgClass(img, i);
                const flags = clsFlags(k);
                const kind = (flags & 0x20) ? "interface" : clsEnum(k) ? "enum" : clsValue(k) ? "struct" : "class";
                const parent = clsParent(k);
                const ns = s(clsNs(k));
                let t = "\n" + (ns && ns !== "?" ? "namespace " + ns + " " : "") + kind + " " + s(clsName(k));
                if (!parent.isNull() && kind === "class") t += " : " + s(clsName(parent));
                t += " {\n";
                iter.writePointer(NULL);
                let f;
                while (!(f = clsFields(k, iter)).isNull()) {
                    const fl = fFlags(f);
                    t += "    " + (ACCESS[fl & 7] || "") + ((fl & 0x10) ? " static " : " ") + s(typeName(fType(f))) + " " + s(fName(f)) + "; // 0x" + fOffset(f).toString(16) + "\n";
                }
                iter.writePointer(NULL);
                let m;
                while (!(m = clsMethods(k, iter)).isNull()) {
                    const fl = mFlags(m, NULL);
                    const fn = m.readPointer();
                    const args = [];
                    for (let p = 0; p < mParams(m); p++) args.push(s(typeName(mParam(m, p))) + " " + s(mParamName(m, p)));
                    t += "    // RVA 0x" + (fn.isNull() ? "0" : fn.sub(mod.base).toString(16)) + "\n    " + (ACCESS[fl & 7] || "") + ((fl & 0x10) ? " static " : " ")
                        + s(typeName(mRet(m))) + " " + s(mName(m)) + "(" + args.join(", ") + ");\n";
                }
                out.write(t + "}\n");
                classes++;
            } catch (e) { out.write("// class " + i + " failed: " + e + "\n"); }
        }
        out.flush();
    }
    out.close();
    log("done: " + classes + " classes -> " + OUT_DIR + "\\dump.cs");
}

let done = false;
const timer = setInterval(() => {
    if (done) return;
    try {
        const mod = Process.findModuleByName(MODULE);
        if (!mod || !unpacked(mod)) return;
        done = true;
        clearInterval(timer);
        log(MODULE + " is unpacked; giving the game 8 s to finish il2cpp init");
        setTimeout(() => { try { dump(mod); } catch (e) { log("FAILED: " + e + "\n" + e.stack); } }, 8000);
    } catch (e) { /* module not ready yet */ }
}, 2000);
log("waiting for " + MODULE + " to unpack");
