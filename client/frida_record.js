/**
 * Non-intrusive Frida recorder for UmamusumePrettyDerby_Jpn.exe.
 * Lets the game talk to the official server normally while capturing:
 * - API URLs (Cute.Http.WWWRequest.Post/3)
 * - Uncompressed MessagePack requests (Gallop.HttpHelper.CompressRequest/1)
 * - Decompressed MessagePack responses (Gallop.HttpHelper.DecompressResponse/1)
 * - CDN asset/manifest URLs (LibNative.Tempest.Downloader.RegisterRequest/2)
 */

"use strict";

function readIl2CppString(p, fnChars, fnLen) {
    try {
        if (!p || p.isNull() || p.compare(ptr("0x10000")) < 0) return "";
        const len = fnLen(p);
        if (len <= 0 || len > 4096) return "";
        return fnChars(p).readUtf16String(len) || "";
    } catch (_) {
        return "";
    }
}

function readIl2CppByteArray(arrPtr) {
    try {
        if (!arrPtr || arrPtr.isNull() || arrPtr.compare(ptr("0x10000")) < 0) return null;
        const len = arrPtr.add(0x18).readU32();
        if (len <= 0 || len > 16 * 1024 * 1024) return null;
        return arrPtr.add(0x20).readByteArray(len);
    } catch (_) {
        return null;
    }
}

function installRecorder(mod) {
    const fn = (name, ret, args) => {
        const p = mod.findExportByName(name);
        if (!p) throw new Error(`Missing export: ${name}`);
        return new NativeFunction(p, ret, args);
    };

    const domainGet = fn("il2cpp_domain_get", "pointer", []);
    const asmOpen = fn("il2cpp_domain_assembly_open", "pointer", ["pointer", "pointer"]);
    const asmGetImage = fn("il2cpp_assembly_get_image", "pointer", ["pointer"]);
    const classFromName = fn("il2cpp_class_from_name", "pointer", ["pointer", "pointer", "pointer"]);
    const methodFromName = fn("il2cpp_class_get_method_from_name", "pointer", ["pointer", "pointer", "int"]);
    const stringChars = fn("il2cpp_string_chars", "pointer", ["pointer"]);
    const stringLen = fn("il2cpp_string_length", "int32", ["pointer"]);

    const domain = domainGet();
    if (domain.isNull()) return false;

    function resolveMethod(asmName, ns, clsName, methodName, argCount) {
        const asm = asmOpen(domain, Memory.allocUtf8String(asmName));
        if (asm.isNull()) return null;
        const img = asmGetImage(asm);
        if (img.isNull()) return null;
        const klass = classFromName(img, Memory.allocUtf8String(ns), Memory.allocUtf8String(clsName));
        if (klass.isNull()) return null;
        const mInfo = methodFromName(klass, Memory.allocUtf8String(methodName), argCount);
        if (mInfo.isNull()) return null;
        return mInfo.readPointer();
    }

    const pWwwPost = resolveMethod("Cute.Http.Assembly.dll", "Cute.Http", "WWWRequest", "Post", 3);
    if (pWwwPost) {
        Interceptor.attach(pWwwPost, {
            onEnter(args) {
                const url = readIl2CppString(args[1], stringChars, stringLen);
                if (url) send({ kind: "api_url", url });
            }
        });
    }

    const pCompress = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "CompressRequest", 1);
    if (pCompress) {
        Interceptor.attach(pCompress, {
            onEnter(args) {
                const raw = readIl2CppByteArray(args[0]);
                if (raw) send({ kind: "req_msgpack", size: raw.byteLength }, raw);
            }
        });
    }

    const pDecompress = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "DecompressResponse", 1);
    if (pDecompress) {
        Interceptor.attach(pDecompress, {
            onLeave(retval) {
                const raw = readIl2CppByteArray(retval);
                if (raw) send({ kind: "resp_msgpack", size: raw.byteLength }, raw);
            }
        });
    }

    const pTempestReg = resolveMethod("LibNative.Runtime.dll", "LibNative.Tempest", "Downloader", "RegisterRequest", 2);
    if (pTempestReg) {
        Interceptor.attach(pTempestReg, {
            onEnter(args) {
                const bodyPtr = args[2];
                if (!bodyPtr || bodyPtr.isNull()) return;
                for (const off of [0x08, 0x18]) {
                    try {
                        const url = readIl2CppString(bodyPtr.add(off).readPointer(), stringChars, stringLen);
                        if (url && url.startsWith("http")) {
                            send({ kind: "cdn_url", url });
                            break;
                        }
                    } catch (_) {}
                }
            }
        });
    }

    send({ kind: "ready", base: mod.base.toString() });
    return true;
}

const waitReady = setInterval(() => {
    const mod = Process.findModuleByName("GameAssembly.dll");
    if (!mod) return;
    try {
        if (installRecorder(mod)) clearInterval(waitReady);
    } catch (err) {
        send({ kind: "error", message: String(err) });
        clearInterval(waitReady);
    }
}, 250);
