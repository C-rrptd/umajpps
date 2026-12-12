/**
 * Version-independent Frida hook for UmamusumePrettyDerby_Jpn.exe.
 * Uses GameAssembly.dll's exported il2cpp_* reflection API so it works
 * across Steam updates without hardcoded RVAs.
 */
"use strict";
// Heavy diagnostics (per-exception backtrace, per-file-call DAT MISS log) stay off: they run on the game thread and stall boot/resume.
// Set to true only while chasing a crash.
const TRACE = false;

const PRIVATE_API_BASE = "http://127.0.0.1:8000/umamusume";
const PRIVATE_HOST_BASE = "http://127.0.0.1:8000";

function rewriteUrl(url) {
    if (!url) return null;
    if (url.startsWith("https://api.games.umamusume.jp/umamusume")) {
        return url.replace("https://api.games.umamusume.jp/umamusume", PRIVATE_API_BASE);
    }
    if (url.startsWith("https://api.games.umamusume.jp")) {
        return url.replace("https://api.games.umamusume.jp", PRIVATE_HOST_BASE);
    }
    if (url.startsWith("https://prd-storage-game-umamusume.akamaized.net")) {
        return url.replace("https://prd-storage-game-umamusume.akamaized.net", PRIVATE_HOST_BASE);
    }
    return null;
}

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

function installHooks(mod) {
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
    const stringNew = fn("il2cpp_string_new", "pointer", ["pointer"]);
    const stringChars = fn("il2cpp_string_chars", "pointer", ["pointer"]);
    const stringLen = fn("il2cpp_string_length", "int32", ["pointer"]);

    const domain = domainGet();
    if (domain.isNull()) {
        console.log("[umaps] il2cpp_domain_get returned null, retrying...");
        return false;
    }


    // ---- runtime method resolver: code address -> Class.Method (built lazily on first exception) ----
    let methodMap = null;
    function buildMethodMap() {
        const getAsms = fn("il2cpp_domain_get_assemblies", "pointer", ["pointer", "pointer"]);
        const asmImg = fn("il2cpp_assembly_get_image", "pointer", ["pointer"]);
        const imgCount = fn("il2cpp_image_get_class_count", "uint32", ["pointer"]);
        const imgClass = fn("il2cpp_image_get_class", "pointer", ["pointer", "uint32"]);
        const clsMethods = fn("il2cpp_class_get_methods", "pointer", ["pointer", "pointer"]);
        const clsName = fn("il2cpp_class_get_name", "pointer", ["pointer"]);
        const mName = fn("il2cpp_method_get_name", "pointer", ["pointer"]);
        const nAsm = Memory.alloc(8);
        const asms = getAsms(domain, nAsm);
        const n = nAsm.readU64().valueOf();
        const iter = Memory.alloc(8);
        const entries = [];
        for (let a = 0; a < n; a++) {
            const img = asmImg(asms.add(a * 8).readPointer());
            const cc = imgCount(img);
            for (let c = 0; c < cc; c++) {
                const k = imgClass(img, c);
                const cn = clsName(k).readUtf8String();
                iter.writePointer(ptr(0));
                for (;;) {
                    const m = clsMethods(k, iter);
                    if (m.isNull()) break;
                    const mp = m.readPointer();
                    if (!mp.isNull()) entries.push([Number(mp), cn + "." + mName(m).readUtf8String()]);
                }
            }
        }
        entries.sort((x, y) => x[0] - y[0]);
        console.log(`[umaps] method map built: ${entries.length} methods`);
        return entries;
    }
    function resolveAddr(a) {
        try {
            if (!methodMap) methodMap = buildMethodMap();
            const v = Number(a);
            let lo = 0, hi = methodMap.length - 1, best = -1;
            while (lo <= hi) {
                const mid = (lo + hi) >> 1;
                if (methodMap[mid][0] <= v) { best = mid; lo = mid + 1; } else hi = mid - 1;
            }
            if (best >= 0 && v - methodMap[best][0] < 0x4000) return `${methodMap[best][1]}+0x${(v - methodMap[best][0]).toString(16)}`;
        } catch (e) { return `resolver-error:${e}`; }
        return `GA+0x${a.sub(mod.base).toString(16)}`;
    }

    function resolveMethod(asmName, ns, clsName, methodName, argCount) {
        const asm = asmOpen(domain, Memory.allocUtf8String(asmName));
        if (asm.isNull()) {
            console.warn(`[umaps] Assembly not found: ${asmName}`);
            return null;
        }
        const img = asmGetImage(asm);
        if (img.isNull()) return null;
        const klass = classFromName(img, Memory.allocUtf8String(ns), Memory.allocUtf8String(clsName));
        if (klass.isNull()) {
            console.warn(`[umaps] Class not found: ${ns}.${clsName}`);
            return null;
        }
        const mInfo = methodFromName(klass, Memory.allocUtf8String(methodName), argCount);
        if (mInfo.isNull()) {
            console.warn(`[umaps] Method not found: ${ns}.${clsName}.${methodName}/${argCount}`);
            return null;
        }
        const mPtr = mInfo.readPointer();
        console.log(`[umaps] Resolved ${ns}.${clsName}.${methodName}/${argCount} -> ${mPtr}`);
        return mPtr;
    }

    // 1. Hook Cute.Http.WWWRequest.Post(url, postData, headers)
    const pWwwPost = resolveMethod("Cute.Http.Assembly.dll", "Cute.Http", "WWWRequest", "Post", 3);
    if (pWwwPost) {
        Interceptor.attach(pWwwPost, {
            onEnter(args) {
                const url = readIl2CppString(args[1], stringChars, stringLen);
                const next = rewriteUrl(url);
                if (next) {
                    console.log(`[umaps] WWWRequest.Post: ${url} -> ${next}`);
                    args[1] = stringNew(Memory.allocUtf8String(next));
                } else if (url) {
                    console.log(`[umaps] WWWRequest.Post (other): ${url}`);
                }
            }
        });
    }

    // 2. Hook Cute.Http.HttpManager.set_ServerUrl(value)
    const pSetServerUrl = resolveMethod("Cute.Http.Assembly.dll", "Cute.Http", "HttpManager", "set_ServerUrl", 1);
    if (pSetServerUrl) {
        Interceptor.attach(pSetServerUrl, {
            onEnter(args) {
                const url = readIl2CppString(args[1], stringChars, stringLen);
                const next = rewriteUrl(url);
                if (next) {
                    console.log(`[umaps] HttpManager.set_ServerUrl: ${url} -> ${next}`);
                    args[1] = stringNew(Memory.allocUtf8String(next));
                }
            }
        });
    }

    // 3. Hook UnityEngine.Networking.UnityWebRequest.set_url, SetUrl, Get, .ctor
    for (const [mName, argc, urlIdx] of [
        ["set_url", 1, 1],
        ["SetUrl", 1, 1],
        ["Get", 1, 0],
        [".ctor", 1, 1],
        [".ctor", 2, 1],
    ]) {
        const pUwrUrl = resolveMethod("UnityEngine.UnityWebRequestModule.dll", "UnityEngine.Networking", "UnityWebRequest", mName, argc);
        if (pUwrUrl) {
            Interceptor.attach(pUwrUrl, {
                onEnter(args) {
                    const url = readIl2CppString(args[urlIdx], stringChars, stringLen);
                    const next = rewriteUrl(url);
                    if (next) {
                        console.log(`[umaps] UnityWebRequest.${mName}/${argc}: ${url} -> ${next}`);
                        args[urlIdx] = stringNew(Memory.allocUtf8String(next));
                    } else if (url && url.startsWith("http")) {
                        console.log(`[umaps] UnityWebRequest.${mName}/${argc} (other): ${url}`);
                    }
                }
            });
        }
    }

    // 4. Bypass Coneshell framing in Gallop.HttpHelper
    const pCompress = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "CompressRequest", 1);
    if (pCompress) {
        Interceptor.replace(pCompress, new NativeCallback((buf) => buf, "pointer", ["pointer"]));
    }
    const pDecompress = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "DecompressResponse", 1);
    if (pDecompress) {
        Interceptor.replace(pDecompress, new NativeCallback((buf) => buf, "pointer", ["pointer"]));
    }

    // 4b. Shop crash: this popup throws on our shop data (DialogItemExchangeSatisfyConditionList.Setup). Skip it.
    const pShopDialog = resolveMethod("umamusume.dll", "Gallop", "MenuShopViewController", "OpenSatisfyConditionListDialog", 0);
    if (pShopDialog) {
        Interceptor.replace(pShopDialog, new NativeCallback(() => {}, "void", ["pointer", "pointer"]));
    }

    // 5. Accept local certs if HTTPS is used
    const pCert = resolveMethod("UnityEngine.UnityWebRequestModule.dll", "UnityEngine.Networking", "CertificateHandler", "ValidateCertificate", 1);
    if (pCert) {
        Interceptor.replace(pCert, new NativeCallback(() => 1, "uint8", ["pointer", "pointer"]));
    }

    // 5b. Backgrounded window froze the game (Unity pauses the player loop when unfocused, so timers/HTTP stall and it shows "not responding").
    // Force Application.runInBackground = true now and keep it true if the game sets it back.
    const pRib = resolveMethod("UnityEngine.CoreModule.dll", "UnityEngine", "Application", "set_runInBackground", 1);
    if (pRib) {
        const setRib = new NativeFunction(pRib, "void", ["uint8", "pointer"]);
        setRib(1, ptr(0));
        Interceptor.attach(pRib, { onEnter(args) { args[0] = ptr(1); } });
    }

    // 6. Hook LibNative.Tempest.Downloader.RegisterRequest(ref int idx, ref Request.Body body)
    const pTempestReg = resolveMethod("LibNative.Runtime.dll", "LibNative.Tempest", "Downloader", "RegisterRequest", 2);
    if (pTempestReg) {
        Interceptor.attach(pTempestReg, {
            onEnter(args) {
                const bodyPtr = args[2];
                if (!bodyPtr || bodyPtr.isNull()) return;
                for (const off of [0x08, 0x18]) {
                    try {
                        const strPtr = bodyPtr.add(off).readPointer();
                        const url = readIl2CppString(strPtr, stringChars, stringLen);
                        if (url && url.startsWith("http")) {
                            const next = rewriteUrl(url);
                            if (next) {
                                console.log(`[umaps] Tempest.RegisterRequest: ${url} -> ${next}`);
                                bodyPtr.add(off).writePointer(stringNew(Memory.allocUtf8String(next)));
                            } else {
                                console.log(`[umaps] Tempest.RegisterRequest (other): ${url}`);
                            }
                            break;
                        }
                    } catch (_) {}
                }
            }
        });
    }

    // 7. Bypass Cyan.Manifest.ManifestSynchronizer.SychronizeManifestDB error so local Persistent/meta is used as-is
    const pSyncManifest = resolveMethod("_Cyan.dll", "Cyan.Manifest", "ManifestSynchronizer", "SychronizeManifestDB", 5);
    if (pSyncManifest) {
        Interceptor.attach(pSyncManifest, {
            onEnter(args) {
                this.sret = args[1];
            },
            onLeave(retval) {
                console.log(`[umaps] ManifestSynchronizer.SychronizeManifestDB -> forcing (Error=null, updated=false)`);
                if (this.sret && !this.sret.isNull() && this.sret.compare(ptr("0x10000")) >= 0) {
                    this.sret.writePointer(ptr(0));
                    this.sret.add(8).writeU8(0);
                }
                if (retval && !retval.isNull() && retval.compare(ptr("0x10000")) >= 0) {
                    retval.writePointer(ptr(0));
                    retval.add(8).writeU8(0);
                }
            }
        });
    }

    // 8. Log MainGameInitializer.SetBootProgress(BootStep step) & HttpHelper._Login
    const pBoot = resolveMethod("umamusume.dll", "Gallop", "MainGameInitializer", "SetBootProgress", 1);
    if (pBoot) {
        Interceptor.attach(pBoot, {
            onEnter(args) {
                console.log(`[umaps] BootStep -> ${args[0].toInt32()}`);
            }
        });
    }
    const pLogin = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "_Login", 1);
    if (pLogin) {
        Interceptor.attach(pLogin, {
            onEnter() {
                console.log("[umaps] Gallop.HttpHelper._Login() called");
            }
        });
    }
    const pCommonErr = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "CommonError", 7);
    if (pCommonErr) {
        Interceptor.attach(pCommonErr, {
            onEnter(args) {
                console.log(`[umaps] HttpHelper.CommonError: type=${args[0].toInt32()} code=${args[1].toInt32()}`);
            }
        });
    }
    const pResume = resolveMethod("umamusume.dll", "Gallop", "MainGameInitializer", "SelectResumeView", 0);
    if (pResume) {
        Interceptor.attach(pResume, {
            onEnter() {
                console.log("[umaps] MainGameInitializer.SelectResumeView() called");
            }
        });
    }
    const pSubProg = resolveMethod("umamusume.dll", "Gallop", "MainGameInitializer", "SetBootSubProgress", 2);
    if (pSubProg) {
        Interceptor.attach(pSubProg, {
            onEnter(args) {
                console.log(`[umaps] SetBootSubProgress called`);
            }
        });
    }

    // 10. Trace exact milestone between _Login and BootStep 4 + capture any C# Exception inside onLoginSuccess
    let inLoginSuccess = false;
    const pOnLoginSuccess = resolveMethod("umamusume.dll", "Gallop", "HttpHelper", "onLoginSuccess", 2);
    if (pOnLoginSuccess) {
        Interceptor.attach(pOnLoginSuccess, {
            onEnter() {
                inLoginSuccess = true;
                console.log("[umaps] Milestone -> HttpHelper.onLoginSuccess (enter)");
            },
            onLeave() {
                inLoginSuccess = false;
                console.log("[umaps] Milestone -> HttpHelper.onLoginSuccess (exit)");
            }
        });
    }

    const pExcCtor = resolveMethod("mscorlib.dll", "System", "Exception", ".ctor", 1);
    const pGetClassName = mod.findExportByName("il2cpp_class_get_name");
    const pObjGetClass = mod.findExportByName("il2cpp_object_get_class");
    if (pExcCtor && pGetClassName && pObjGetClass) {
        const getCls = new NativeFunction(pObjGetClass, "pointer", ["pointer"]);
        const getClsName = new NativeFunction(pGetClassName, "pointer", ["pointer"]);
        Interceptor.attach(pExcCtor, {
            onEnter(args) {
                if (!inLoginSuccess) return;
                try {
                    const clsName = getClsName(getCls(args[0])).readUtf8String();
                    const msg = readIl2CppString(args[1], stringChars, stringLen);
                    const bt = Thread.backtrace(this.context, Backtracer.ACCURATE)
                        .slice(0, 30)
                        .map((a) => resolveAddr(a))
                        .join(" <- ");
                    console.error(`[umaps] C# Exception in onLoginSuccess: ${clsName}: ${msg} | bt: ${bt}`);
                } catch (_) {}
            }
        });
    }

    for (const [asm, ns, cls, m, argc] of [
        ["umamusume.dll", "Gallop", "WorkUserData", "SetUserData", 1],
        ["umamusume.dll", "Gallop", "WorkCharaData", "UpdateAll", 1],
        ["umamusume.dll", "Gallop", "WorkCardData", "UpdateAll", 1],
        ["umamusume.dll", "Gallop", "WorkSupportCardData", "UpdateAll", 1],
        ["umamusume.dll", "Gallop", "WorkItemData", "UpdateAll", 2],
        ["umamusume.dll", "Gallop", "WorkMainStoryData", "Setup", 1],
        ["umamusume.dll", "Gallop", "WorkAlreadyReadData", "UpdateAll", 1],
        ["umamusume.dll", "Gallop", "WorkStoryEventData", "UpdateAll", 1],
        ["umamusume.dll", "Gallop", "WorkHeroesData", "Apply", 1],
        ["umamusume.dll", "Gallop", "WorkProductOpenData", "Apply", 1],
        ["umamusume.dll", "Gallop", "WorkTrainingReportData", "UpdateLoad", 1],
        ["umamusume.dll", "Gallop", "WorkBannerData", "ApplyUserAdditionalBannerIdArray", 1],
        ["umamusume.dll", "Gallop", "ServerDefine", "Set", 1],
        ["umamusume.dll", "Gallop", "MainGameInitializer", "ConfirmLoginDownload", 2],
        ["umamusume.dll", "Gallop", "MainGameInitializer", "InitializeSupportCardMasterExtend", 0],
        ["Cute.Http.Assembly.dll", "Cute.Http", "HttpManager", "DisposeCurrentOperation", 0],
    ]) {
        const p = resolveMethod(asm, ns, cls, m, argc);
        if (p) {
            Interceptor.attach(p, {
                onEnter() {
                    console.log(`[umaps] Milestone -> ${cls}.${m}`);
                }
            });
        }
    }
    const pLogErr = resolveMethod("UnityEngine.CoreModule.dll", "UnityEngine", "Debug", "LogError", 1);
    if (pLogErr) {
        Interceptor.attach(pLogErr, {
            onEnter(args) {
                const msg = readIl2CppString(args[0], stringChars, stringLen);
                if (msg) console.error(`[umaps] Unity LogError: ${msg}`);
            }
        });
    }
    const pLogExc = resolveMethod("UnityEngine.CoreModule.dll", "UnityEngine", "Debug", "LogException", 1);
    if (pLogExc && pGetClassName && pObjGetClass) {
        const getCls = new NativeFunction(pObjGetClass, "pointer", ["pointer"]);
        const getClsName = new NativeFunction(pGetClassName, "pointer", ["pointer"]);
        Interceptor.attach(pLogExc, {
            onEnter(args) {
                try {
                    const exc = args[0];
                    if (exc && !exc.isNull()) {
                        const clsName = getClsName(getCls(exc)).readUtf8String();
                        const msgPtr = exc.add(0x10).readPointer();
                        const msg = readIl2CppString(msgPtr, stringChars, stringLen);
                        console.error(`[umaps] Unity Exception: ${clsName}: ${msg}`);
                    }
                } catch (_) {}
            }
        });
    }


    // 11. Log every native-raised exception (class, message, backtrace) -- finds why onLoginSuccess dies
    const pRaise = mod.findExportByName("il2cpp_raise_exception");
    if (pRaise && pObjGetClass && pGetClassName) {
        const rGetCls = new NativeFunction(pObjGetClass, "pointer", ["pointer"]);
        const rGetName = new NativeFunction(pGetClassName, "pointer", ["pointer"]);
        Interceptor.attach(pRaise, {
            onEnter(args) {
                try {
                    const cls = rGetName(rGetCls(args[0])).readUtf8String();
                    const msgs = [0x18, 0x20, 0x28]
                        .map((o) => readIl2CppString(args[0].add(o).readPointer(), stringChars, stringLen))
                        .filter(Boolean);
                    const bt = Thread.backtrace(this.context, Backtracer.FUZZY)
                        .slice(0, 6)
                        .map((a) => `GA+${a.sub(mod.base)}`)
                        .join(" <- ");
                    console.error(`[umaps] RAISE ${cls}: ${msgs.join(" | ")} | ${bt}`);
                } catch (e) {
                    console.error("[umaps] raise-log failed:", e);
                }
            }
        });
    } else {
        console.warn("[umaps] il2cpp_raise_exception not available");
    }

    // 11b. How does the process die? The il2cpp_raise_exception hook above misses runtime-raised NullReference / KeyNotFound
    // (IL2CPP raises those internally). An unhandled one ends in abort/terminate with the managed frames still on the stack.
    const frames = (ctx) => Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 40).map((a) => resolveAddr(a));
    const deathBt = (ctx) => frames(ctx).join("\n    <- ");
    // IL2CPP raises every managed exception through SEH, so this fires hundreds of times at boot. Print each distinct
    // managed call chain once (frames that resolve to a Class.Method) and skip pure-native noise and single-step.
    const seenSig = new Set();
    const seenAt = new Set();  // cheap pre-check: backtrace + method-map lookups ran for EVERY exception on the faulting (game) thread
    if (TRACE) Process.setExceptionHandler((d) => {
        if (d.type === "single-step") return false;
        const at = d.type + "|" + d.address; if (seenAt.has(at)) return false; seenAt.add(at);
        const fr = frames(d.context), named = fr.filter((f) => !f.startsWith("GA+"));
        if (!named.length) return false;
        const sig = d.type + "|" + named.slice(0, 6).join("<");
        if (seenSig.has(sig) || seenSig.size > 60) return false;
        seenSig.add(sig);
        console.error(`[umaps] EXCEPTION ${d.type}\n    ${fr.join("\n    <- ")}`);
        return false;
    });
    for (const [modName, fnName] of [
        ["ucrtbase.dll", "abort"], ["ucrtbase.dll", "terminate"], ["ucrtbase.dll", "_exit"], ["ucrtbase.dll", "exit"],
        ["vcruntime140.dll", "terminate"], ["kernel32.dll", "ExitProcess"], ["kernel32.dll", "TerminateProcess"],
        ["kernelbase.dll", "RaiseFailFastException"], ["kernel32.dll", "RaiseFailFastException"],
    ]) {
        const m = Process.findModuleByName(modName);
        const p = m && m.findExportByName(fnName);
        if (p) Interceptor.attach(p, { onEnter() { console.error(`[umaps] DEATH ${modName}!${fnName}\n    ${deathBt(this.context)}`); } });
    }

    // 12. Log WorkMainStoryData.Setup exit so we know if it returned or threw
    const pMsSetup = resolveMethod("umamusume.dll", "Gallop", "WorkMainStoryData", "Setup", 1);
    if (pMsSetup) {
        Interceptor.attach(pMsSetup, {
            onLeave() {
                console.log("[umaps] WorkMainStoryData.Setup returned normally");
            }
        });
    }

    // 13. Skip login-time handlers that choke on our stub data (private server has no collect-raid event).
    for (const [cls, m] of [["WorkCollectRaidData", "UpdateAtLogin"]]) {
        for (let argc = 0; argc <= 3; argc++) {
            const p = resolveMethod("umamusume.dll", "Gallop", cls, m, argc);
            if (p) {
                Interceptor.replace(p, new NativeCallback(function () {
                    console.log(`[umaps] Skipped ${cls}.${m}`);
                }, "void", ["pointer", "pointer", "pointer"]));
                break;
            }
        }
    }

    console.log(`[umaps] Dynamic IL2CPP hooks active on GameAssembly.dll @ ${mod.base}`);
    return true;
}

const waitReady = setInterval(() => {
    const mod = Process.findModuleByName("GameAssembly.dll");
    if (!mod) return;
    try {
        if (installHooks(mod)) {
            clearInterval(waitReady);
        }
    } catch (err) {
        console.error("[umaps] Init error:", err);
        clearInterval(waitReady);
    }
}, 300);

// 14. Which dat file does the client fail to find? ("video load failed -> title" names no file.) Log every failed
// CreateFileW / GetFileAttributes* under Persistent\dat. The last path is the hash to look up in meta (a.h).
if (TRACE) (() => {  // a JS callback on every file call of the game: diagnostics only
    const kb = Process.findModuleByName("kernelbase.dll") || Process.findModuleByName("kernel32.dll");
    const isDat = (p) => p && /\\dat\\/i.test(p);
    const miss = (fn, path) => console.error(`[umaps] DAT MISS ${fn}: ${path}`);
    const hook = (name, failed) => {
        const p = kb && kb.findExportByName(name);
        if (!p) return console.warn(`[umaps] ${name} not found`);
        Interceptor.attach(p, {
            onEnter(args) { this.path = args[0].isNull() ? "" : args[0].readUtf16String(); },
            onLeave(ret) { if (isDat(this.path) && failed(ret)) miss(name, this.path); },
        });
    };
    hook("CreateFileW", (r) => r.equals(ptr(-1)));                // INVALID_HANDLE_VALUE
    hook("GetFileAttributesW", (r) => r.toUInt32() === 0xffffffff); // INVALID_FILE_ATTRIBUTES
    hook("GetFileAttributesExW", (r) => r.toInt32() === 0);
})();
