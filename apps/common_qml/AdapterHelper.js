function getActiveAdapter() {
    if (typeof librarianAdmin !== "undefined" && librarianAdmin) return librarianAdmin;
    if (typeof studentAdmin !== "undefined" && studentAdmin) return studentAdmin;
    if (typeof boothAdapter !== "undefined" && boothAdapter) return boothAdapter;
    return null;
}

function safeParseJson(raw, fallback, context) {
    if (raw === null || raw === undefined || raw === "") {
        return fallback;
    }
    if (typeof raw !== "string") {
        return raw;
    }
    try {
        return JSON.parse(raw);
    } catch (e) {
        console.warn("safeParseJson failed" + (context ? (" [" + context + "]") : "") + ":", e);
        return fallback;
    }
}
