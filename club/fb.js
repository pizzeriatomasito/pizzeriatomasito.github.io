// Club Tomasito: conexión con Firebase y reglas compartidas por la página del cliente y la del admin.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import { getAuth } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore.js";

// Configuración web del proyecto de Firebase (no es secreta: la seguridad está en las reglas de Firestore).
export const FB_CONFIG = {
  apiKey: "AIzaSyBY8aOyxN_K-Rk113CMuHrIzsJMfdULNaI",
  authDomain: "club-tomasito.firebaseapp.com",
  projectId: "club-tomasito",
  storageBucket: "club-tomasito.firebasestorage.app",
  messagingSenderId: "386342305919",
  appId: "1:386342305919:web:7175511dc735aa92d77f4a"
};

export const LISTO = !FB_CONFIG.apiKey.startsWith("PEGAR");
// El panel admin y la página de socios usan sesiones separadas, así una no cierra la otra en la misma compu.
export const app = initializeApp(FB_CONFIG, location.pathname.includes("admin") ? "[DEFAULT]" : location.pathname.includes("/red") ? "red" : "socios");
export const auth = getAuth(app);
export const db = getFirestore(app);

// Los socios entran con teléfono + PIN. Por dentro, Firebase usa una cuenta con este mail interno.
export const MAIL_DOM = "socios.tomasito.app";
export const socioMail = (tel, ver) => tel + "." + (ver || 1) + "@" + MAIL_DOM;
export const socioPass = pin => "tmst-" + pin + "-club";
// Comercios de la Red Tomasito: entran con su código + PIN a club/red.html.
export const partnerMail = (pid, ver) => pid + "." + (ver || 1) + "@red.tomasito.app";
export const partnerPass = pin => "tmst-" + pin + "-red";
export const slug = s => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "").slice(0, 16);

// Niveles por defecto (el admin los puede cambiar en config/club).
export const CONFIG_DEF = {
  niveles: [
    { id: "bronce", nombre: "Bronce", min: 0, pct: 5, color: "#b5743a", beneficios: ["5% de tus compras vuelve en puntos"] },
    { id: "plata", nombre: "Plata", min: 150000, pct: 6, color: "#8d99a6", beneficios: ["6% de tus compras vuelve en puntos"] },
    { id: "oro", nombre: "Oro", min: 400000, pct: 8, color: "#d4a017", beneficios: ["8% de tus compras vuelve en puntos", "Regalo en tu cumpleaños", "Premios exclusivos"] }
  ],
  plus: { nombre: "Club Tomasito Plus", precio: 9900, link: "", mult: 2, color: "#cf0a2c",
    beneficios: ["Pizzas 100% con puntos (sin pagar la mitad)", "Puntos dobles en cada compra", "Premios exclusivos Plus"] },
  // Multiplicador por día de la semana (0 domingo … 6 sábado). Ej.: { "2": 2 } = martes puntos dobles.
  promos: {},
  referidos: { puntos: 2000 },
  vencMeses: 12,
  diasCanje: 7,
  whatsapp: "5492915111243"
};

// Teléfono: deja solo números y lo pasa a 10 dígitos de Argentina (ej. 2914567890).
export function normTel(s) {
  let d = String(s || "").replace(/\D/g, "");
  if (d.startsWith("549")) d = d.slice(3); else if (d.startsWith("54")) d = d.slice(2);
  if (d.startsWith("0")) d = d.slice(1);
  if (d.length === 12 && d.startsWith("291") && d.slice(3, 5) === "15") d = "291" + d.slice(5);
  if (d.length === 9 && d.startsWith("15")) d = "291" + d.slice(2);
  return d.length === 10 ? d : "";
}
// Busca un teléfono escrito dentro de un texto, como "ANDREA 2914567890" o "Juan 15-456-7890".
export function telEnTexto(s) {
  const m = String(s || "").match(/(?:\+?54\s*9?\s*)?(?:0?291|15)?[\s\-./]*\d[\d\s\-./]{5,13}\d/g);
  if (!m) return "";
  for (const x of m) { const t = normTel(x); if (t) return t; }
  return "";
}

// DNI: 7 u 8 números (acepta puntos: 30.123.456).
export function normDni(s) { const d = String(s || "").replace(/\D/g, "").replace(/^0+/, ""); return /^\d{7,8}$/.test(d) ? d : ""; }
// Busca teléfono o DNI escrito en el nombre del cliente de Fudo: "ANDREA 2914567890" o "ANDREA 30123456".
export function idEnTexto(s) {
  const tel = telEnTexto(s);
  const m = String(s || "").match(/(?<![\d.])\d{1,2}\.?\d{3}\.?\d{3}(?![\d.])/g) || [];
  const dni = m.map(normDni).find(Boolean) || "";
  return { tel, dni: tel ? "" : dni };
}
export const claveDni = dni => "D" + dni;
export const mesKey = d => { const x = new Date(d); return x.getFullYear() + "-" + String(x.getMonth() + 1).padStart(2, "0"); };
// Gasto de los últimos 12 meses (incluye el mes actual) a partir de gastoMes {"2026-12": 45000, ...}.
export function gasto12(gastoMes, hoy) {
  const h = hoy ? new Date(hoy) : new Date(); let t = 0;
  for (let i = 0; i < 12; i++) { const d = new Date(h.getFullYear(), h.getMonth() - i, 1); t += (gastoMes || {})[mesKey(d)] || 0; }
  return t;
}
export function nivelDe(cfg, gasto) {
  const ns = [...cfg.niveles].sort((a, b) => a.min - b.min); let n = ns[0];
  for (const x of ns) if (gasto >= x.min) n = x;
  const sig = ns.find(x => x.min > gasto) || null;
  return { nivel: n, siguiente: sig, falta: sig ? sig.min - gasto : 0 };
}
// ¿El socio tiene Plus vigente? (plusHasta lo escribe solo el admin en saldos/{tel}).
export const esPlus = (saldo, cuando) => !!(saldo && saldo.plusHasta && saldo.plusHasta.toMillis() > (cuando ? new Date(cuando).getTime() : Date.now()));
// Lo que cuesta un premio para este socio: { puntos, pagar }.
export const costoPremio = (p, plus) => p.tipo === "mixto" && !plus ? { puntos: p.mitad, pagar: p.puntos - p.mitad } : { puntos: p.puntos, pagar: 0 };
export const DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
// Multiplicador de la promo del día para una fecha (hora de Argentina).
export const multDia = (cfg, fecha) => { const d = new Date(new Date(fecha || Date.now()).toLocaleString("en-US", { timeZone: "America/Argentina/Buenos_Aires" })).getDay(); return Number((cfg.promos || {})[d]) > 1 ? Number(cfg.promos[d]) : 1; };
export const pesos = n => "$" + Math.round(n || 0).toLocaleString("es-AR");
export const pts = n => Math.round(n || 0).toLocaleString("es-AR");
export const fechaCorta = ts => { const d = ts && ts.toDate ? ts.toDate() : new Date(ts); return isNaN(d) ? "" : d.toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit", year: "2-digit" }); };
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export function codigoCanje() { const A = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; let s = ""; const r = crypto.getRandomValues(new Uint32Array(6)); for (const v of r) s += A[v % A.length]; return s; }
