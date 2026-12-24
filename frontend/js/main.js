const API_URL = (window.location.protocol === "http:" || window.location.protocol === "https:")
    ? `${window.location.protocol}//${window.location.host}`
    : "http://127.0.0.1:8000";
const LAB_CONFIG_KEY = "lqg_lab_config";
const SESSION_KEY = "lqg_lab_session";
const SELECTION_KEY = "lqg_lab_selection";

const DEFAULT_LAB_CONFIG = {
    drone: { mass: 1.2, ixx: 0.015, iyy: 0.015, izz: 0.03, g: 9.81 },
    lqg: {
        q_diag: [10, 10, 25, 10, 10, 10, 1, 1, 1, 1, 1, 1],
        r_diag: [1, 1, 1, 1],
        w_diag: Array(12).fill(0.01),
        v_diag: Array(12).fill(0.1)
    }
};

const NAV_ITEMS = [
    { id: "dashboard", href: "index.html", label: "اللوحة" },
    { id: "gcs", href: "gcs.html", label: "GCS" },
    { id: "models", href: "models.html", label: "النماذج" },
    { id: "controller", href: "controller.html", label: "LQG" },
    { id: "simulation", href: "simulation.html", label: "المحاكاة" },
    { id: "sensors", href: "sensors.html", label: "الحساسات" },
    { id: "estimation", href: "estimation.html", label: "التقدير" },
    { id: "mission", href: "mission.html", label: "المهام" },
    { id: "environment", href: "environment.html", label: "البيئة" },
    { id: "analysis", href: "analysis.html", label: "التحليل" },
    { id: "charts", href: "charts.html", label: "الرسوم" },
    { id: "compare", href: "compare.html", label: "المقارنة" },
    { id: "reports", href: "reports.html", label: "التقارير" },
    { id: "settings", href: "settings.html", label: "الإعدادات" }
];

function renderAppShell(activePage) {
    renderHeader(activePage);
}

function getLabConfig() {
    try {
        const raw = localStorage.getItem(LAB_CONFIG_KEY);
        if (!raw) return structuredClone(DEFAULT_LAB_CONFIG);
        const parsed = JSON.parse(raw);
        return {
            drone: { ...DEFAULT_LAB_CONFIG.drone, ...(parsed.drone || {}) },
            lqg: {
                q_diag: parsed.lqg?.q_diag || DEFAULT_LAB_CONFIG.lqg.q_diag,
                r_diag: parsed.lqg?.r_diag || DEFAULT_LAB_CONFIG.lqg.r_diag,
                w_diag: parsed.lqg?.w_diag || DEFAULT_LAB_CONFIG.lqg.w_diag,
                v_diag: parsed.lqg?.v_diag || DEFAULT_LAB_CONFIG.lqg.v_diag
            }
        };
    } catch {
        return structuredClone(DEFAULT_LAB_CONFIG);
    }
}

function saveLabConfig(partial) {
    const current = getLabConfig();
    const next = {
        drone: { ...current.drone, ...(partial.drone || {}) },
        lqg: {
            q_diag: partial.lqg?.q_diag || current.lqg.q_diag,
            r_diag: partial.lqg?.r_diag || current.lqg.r_diag,
            w_diag: partial.lqg?.w_diag || current.lqg.w_diag,
            v_diag: partial.lqg?.v_diag || current.lqg.v_diag
        }
    };
    localStorage.setItem(LAB_CONFIG_KEY, JSON.stringify(next));
    return next;
}

function getSession() {
    try {
        return JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    } catch {
        return null;
    }
}

function setSession(user) {
    localStorage.setItem(SESSION_KEY, JSON.stringify(user));
}

function clearSession() {
    localStorage.removeItem(SESSION_KEY);
}

function requireAuth(activePage) {
    if (activePage === "login") return true;
    const session = getSession();
    if (!session) {
        window.location.href = "login.html";
        return false;
    }
    return true;
}

function getSelection() {
    try {
        return JSON.parse(localStorage.getItem(SELECTION_KEY) || "{}");
    } catch {
        return {};
    }
}

function saveSelection(partial) {
    const next = { ...getSelection(), ...partial };
    localStorage.setItem(SELECTION_KEY, JSON.stringify(next));
    return next;
}

function parseDiagCsv(value, expectedLength, label) {
    const parts = value.split(",").map(x => x.trim()).filter(x => x.length > 0);
    if (parts.length !== expectedLength) {
        throw new Error(`${label} يجب أن يحتوي على ${expectedLength} قيمة (الموجود: ${parts.length})`);
    }
    const nums = parts.map(x => parseFloat(x));
    if (nums.some(n => Number.isNaN(n))) throw new Error(`${label} يحتوي على قيم غير رقمية`);
    return nums;
}

function formatApiDetail(detail) {
    if (!detail) return "حدث خطأ غير معروف";
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map(d => d.msg || JSON.stringify(d)).join(" | ");
    return JSON.stringify(detail);
}

function authHeaders(extra = {}) {
    const session = getSession();
    const headers = { ...extra };
    if (session?.UserName) headers["X-User-Name"] = session.UserName;
    return headers;
}

function hasPermission(code) {
    const session = getSession();
    const perms = session?.permissions || [];
    return perms.includes(code);
}

async function apiGet(path) {
    try {
        const res = await fetch(`${API_URL}${path}`, { headers: authHeaders() });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(formatApiDetail(data.detail));
        return data;
    } catch (err) {
        if (err.name === "TypeError" || /Failed to fetch|NetworkError|fetch/i.test(err.message || "")) {
            throw new Error("تعذر الاتصال بالخادم. شغّل Backend ثم افتح: http://127.0.0.1:8000/login.html");
        }
        throw err;
    }
}

async function apiPost(path, body) {
    try {
        const res = await fetch(`${API_URL}${path}`, {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(body)
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(formatApiDetail(data.detail));
        return data;
    } catch (err) {
        if (err.name === "TypeError" || /Failed to fetch|NetworkError|fetch/i.test(err.message || "")) {
            throw new Error("تعذر الاتصال بالخادم. شغّل Backend ثم افتح: http://127.0.0.1:8000/login.html");
        }
        throw err;
    }
}

async function apiPut(path, body) {
    try {
        const res = await fetch(`${API_URL}${path}`, {
            method: "PUT",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(body || {})
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(formatApiDetail(data.detail));
        return data;
    } catch (err) {
        if (err.name === "TypeError" || /Failed to fetch|NetworkError|fetch/i.test(err.message || "")) {
            throw new Error("تعذر الاتصال بالخادم. شغّل Backend ثم افتح: http://127.0.0.1:8000/login.html");
        }
        throw err;
    }
}

function renderHeader(activePage) {
    if (!requireAuth(activePage)) return;

    const session = getSession();
    const headerHTML = `
    <header class="glass-panel sticky top-4 z-50 rounded-2xl mb-8 px-4 py-3 flex flex-wrap justify-between items-center gap-3">
        <div class="flex items-center gap-3">
            <div class="p-2 bg-sky-500/10 border border-sky-500/30 rounded-xl">
                <svg class="w-6 h-6 text-sky-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8"></path>
                </svg>
            </div>
            <div>
                <h1 class="text-lg font-black bg-gradient-to-r from-sky-400 via-cyan-300 to-emerald-400 bg-clip-text text-transparent">AUTOPILOT LQG LAB</h1>
                <p class="text-[11px] text-slate-400">نظام الطيار الآلي لطائرة التصوير</p>
            </div>
        </div>
        <nav class="flex items-center gap-1 bg-slate-900/60 p-1 rounded-xl border border-slate-800 overflow-x-auto max-w-full"></nav>
        <div class="flex items-center gap-3">
            <div class="text-left hidden sm:block">
                <p id="header-user-name" class="text-xs text-slate-200 font-medium"></p>
                <p id="header-user-role" class="text-[10px] text-slate-500"></p>
            </div>
            <span id="server-status-dot" class="h-2.5 w-2.5 rounded-full bg-amber-500 animate-ping"></span>
            <span id="server-status-text" class="text-[11px] text-slate-400">فحص...</span>
            <button onclick="logout()" class="text-[11px] text-rose-300 border border-rose-500/30 px-2 py-1 rounded-lg hover:bg-rose-500/10">خروج</button>
        </div>
    </header>`;
    const el = document.getElementById("app-header");
    if (el) {
        el.innerHTML = headerHTML;
        const nav = el.querySelector("nav");
        NAV_ITEMS.forEach(item => {
            const link = document.createElement("a");
            link.href = item.href;
            link.className = `px-2.5 py-1.5 rounded-lg text-xs font-medium transition whitespace-nowrap ${
                activePage === item.id
                    ? "bg-sky-500/20 text-sky-300 border border-sky-500/30"
                    : "text-slate-400 hover:text-slate-200"
            }`;
            link.textContent = item.label;
            nav.appendChild(link);
        });
        el.querySelector("#header-user-name").textContent = session?.FullName || session?.UserName || "";
        el.querySelector("#header-user-role").textContent = session?.RoleName || "";
    }
    checkServerConnection();
}

function logout() {
    clearSession();
    window.location.href = "login.html";
}

async function checkServerConnection() {
    const dot = document.getElementById("server-status-dot");
    const text = document.getElementById("server-status-text");
    if (!dot || !text) return;
    try {
        const res = await fetch(`${API_URL}/api/health`);
        if (!res.ok) throw new Error();
        const data = await res.json().catch(() => ({}));
        const ver = data.version || "?";
        const okV3 = String(ver).startsWith("3.");
        if (!okV3) {
            dot.className = "h-2.5 w-2.5 rounded-full bg-amber-400";
            text.innerText = `خادم قديم ${ver} — أعد التشغيل`;
            text.className = "text-[11px] text-amber-400";
            text.title = "stop_server ثم start_server.bat أو start_gcs.bat";
            return;
        }
        dot.className = "h-2.5 w-2.5 rounded-full bg-emerald-400 shadow-[0_0_8px_#10b981]";
        text.innerText = `متصل v${ver}`;
        text.className = "text-[11px] text-emerald-400";
    } catch {
        dot.className = "h-2.5 w-2.5 rounded-full bg-rose-500";
        text.innerText = "غير متصل";
        text.className = "text-[11px] text-rose-400";
    }
}

function statusBadgeClass(status) {
    if ((status || "").includes("مستقر")) return "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
    if ((status || "").includes("تقارب")) return "bg-amber-500/10 text-amber-400 border-amber-500/20";
    return "bg-rose-500/10 text-rose-400 border-rose-500/20";
}







