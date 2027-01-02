"""Club Tomasito: suma puntos automáticamente con las ventas cerradas de Fudo (Washington).

Corre cada 5 minutos desde GitHub Actions. Lee las ventas nuevas por la API de Fudo, busca el teléfono
o DNI del cliente (cliente asignado en Fudo, nombre escrito en la venta o comentario) y suma los puntos
en Firestore con las mismas reglas que el panel (club/admin.html, función sumarCompra).
Si el comentario dice "no sumar", la venta no suma. Las ventas de PedidosYa y Rappi no suman.
Control de uso raro: si un número ya sumó una compra ese día (config/club.topeDia, por defecto 1), la venta
siguiente queda retenida en "retenidas/" hasta que un admin la autorice o la rechace desde el panel.
"""
import json, os, re, sys, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

API = "https://api.fu.do/v1alpha1"
LOCAL, PREFIJO = "Washington", "W-"
AR = timezone(timedelta(hours=-3))

CONFIG_DEF = {
    "niveles": [{"id": "bronce", "nombre": "Bronce", "min": 0, "pct": 5}, {"id": "plata", "nombre": "Plata", "min": 150000, "pct": 6},
                {"id": "oro", "nombre": "Oro", "min": 400000, "pct": 8}],
    "plus": {"mult": 2}, "promos": {}, "referidos": {"puntos": 2000}, "vencMeses": 12,
}
DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"]


# ---------- Fudo ----------
def req(url, data=None, token=None):
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data else None, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=60) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        sys.exit(f"Fudo respondió {e.code} en {url.split('?')[0]}: {e.read().decode()[:300]}")


def ventas_desde(tok, desde):
    """Ventas creadas desde `desde` (UTC), en orden de creación, con su cliente."""
    out, inc, page = [], {}, 1
    iso = desde.strftime("%Y-%m-%dT%H:%M:%SZ")
    while True:
        d = req(f"{API}/sales?page%5Bsize%5D=100&page%5Bnumber%5D={page}&filter%5BcreatedAt%5D=gte.{iso}&include=customer,payments.paymentMethod", token=tok)
        metodos = {x["id"]: x["attributes"].get("name") or "" for x in d.get("included", []) if x["type"] == "PaymentMethod"}
        for x in d.get("included", []):
            at = dict(x["attributes"])
            if x["type"] == "Payment":
                at["_metodo"] = metodos.get((((x.get("relationships") or {}).get("paymentMethod") or {}).get("data") or {}).get("id"), "")
            inc[(x["type"], x["id"])] = at
        out += d.get("data", [])
        if len(d.get("data", [])) < 100 or page >= 20:
            return out, inc
        page += 1


# ---------- identificación ----------
def norm_tel(s):
    d = re.sub(r"\D", "", str(s or ""))
    if d.startswith("549"): d = d[3:]
    elif d.startswith("54"): d = d[2:]
    if d.startswith("0"): d = d[1:]
    if len(d) == 12 and d.startswith("291") and d[3:5] == "15": d = "291" + d[5:]
    if len(d) == 9 and d.startswith("15"): d = "291" + d[2:]
    return d if len(d) == 10 else ""


def tel_en_texto(s):
    for m in re.findall(r"(?:\+?54\s*9?\s*)?(?:0?291|15)?[\s\-./]*\d[\d\s\-./]{5,13}\d", str(s or "")):
        t = norm_tel(m)
        if t:
            return t
    return ""


def norm_dni(s):
    d = re.sub(r"\D", "", str(s or "")).lstrip("0")
    return d if re.fullmatch(r"\d{7,8}", d) else ""


def dni_en_texto(s):
    for m in re.findall(r"(?<![\d.])\d{1,2}\.?\d{3}\.?\d{3}(?![\d.])", str(s or "")):
        d = norm_dni(m)
        if d:
            return d
    return ""


def metodos_pago(venta, inc):
    out = []
    for p in (((venta.get("relationships") or {}).get("payments") or {}).get("data") or []):
        pay = inc.get(("Payment", p["id"]))
        if pay is None:
            continue
        out.append(pay.get("_metodo", ""))
    return out


def identificar(venta, inc):
    """Devuelve (tel, dni, nombre), None si la venta no debe sumar, o False si no hay a quién sumarle."""
    a = venta["attributes"]
    # PedidosYa y Rappi se reconocen por el medio de pago ("Online Rappi", "Online Pedidos Ya", "Efectivo Pedidos Ya").
    if any(re.search(r"rappi|pedidos\s*ya", m, re.I) for m in metodos_pago(venta, inc)):
        return None
    textos = [a.get("customerName") or "", a.get("comment") or ""]
    anon = a.get("anonymousCustomer") or {}
    if isinstance(anon, dict):
        textos += [str(v) for v in anon.values() if v]
    cli = (((venta.get("relationships") or {}).get("customer") or {}).get("data")) or None
    c = inc.get(("Customer", cli["id"])) if cli else None
    todo = " ".join(textos + ([c.get("name") or "", str(c.get("origin") or "")] if c else []))
    if re.search(r"no\s*sumar", a.get("comment") or "", re.I):
        return None
    if re.search(r"pedidos\s*ya|rappi", todo, re.I):
        return None
    tel = norm_tel(c.get("phone")) if c else ""
    dni = norm_dni(c.get("vatNumber")) if c else ""
    for t in textos:
        tel = tel or tel_en_texto(t)
    if not tel:
        for t in textos:
            dni = dni or dni_en_texto(t)
    nombre = (c.get("name") if c else "") or (anon.get("name") if isinstance(anon, dict) else "") or re.sub(r"[\d\-/().+]+", " ", a.get("customerName") or "").strip()
    nombre = re.sub(r"\b\d{6,}\b", " ", nombre)  # sin DNI ni teléfono pegados al nombre
    return (tel, dni, re.sub(r"\s+", " ", nombre).strip()) if (tel or dni) else False


# ---------- reglas de puntos (iguales a club/admin.html) ----------
def mes_key(d):
    return f"{d.year}-{d.month:02d}"


def gasto12(gm, hoy):
    t = 0
    for i in range(12):
        y, m = hoy.year, hoy.month - i
        while m <= 0:
            m += 12; y -= 1
        t += (gm or {}).get(f"{y}-{m:02d}", 0)
    return t


def nivel_de(cfg, gasto):
    ns = sorted(cfg["niveles"], key=lambda n: n["min"]); n = ns[0]
    for x in ns:
        if gasto >= x["min"]:
            n = x
    return n


def sumar_meses(d, k):
    m = d.month - 1 + k; y = d.year + m // 12; m = m % 12 + 1
    import calendar
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


INICIO_DEF = "2027-01-01"   # los puntos automáticos empiezan a contar desde acá


def main():
    sa = os.environ.get("FIREBASE_SA", "").strip()
    if not sa:
        print("Falta el secreto FIREBASE_SA: no se suman puntos todavía."); return
    from google.cloud import firestore
    from google.oauth2 import service_account
    info = json.loads(sa)
    db = firestore.Client(project=info["project_id"], credentials=service_account.Credentials.from_service_account_info(info))

    cs = db.document("config/club").get()
    cfg = {**CONFIG_DEF, **(cs.to_dict() if cs.exists else {})}
    cfg["plus"] = {**CONFIG_DEF["plus"], **(cfg.get("plus") or {})}
    cfg["referidos"] = {**CONFIG_DEF["referidos"], **(cfg.get("referidos") or {})}

    est_ref = db.document("config/syncFudo")
    est = est_ref.get().to_dict() if est_ref.get().exists else {}
    ahora = datetime.now(timezone.utc)
    # Fecha de arranque: config/club.autoDesde ("AAAA-MM-DD", hora de Argentina) o INICIO_DEF.
    try:
        inicio = datetime.fromisoformat(str(cfg.get("autoDesde") or INICIO_DEF) + "T00:00:00-03:00")
    except ValueError:
        inicio = datetime.fromisoformat(INICIO_DEF + "T00:00:00-03:00")
    if ahora < inicio:
        est_ref.set({"ultima": ahora, "pausaHasta": inicio}, merge=True)
        print(f"En pausa: los puntos automáticos arrancan el {inicio.strftime('%d/%m/%Y')}."); return
    # Repasa desde la última corrida con margen, pero nunca antes de la fecha de arranque.
    desde = max((est.get("hasta") or ahora) - timedelta(hours=3), inicio)
    tok = req("https://auth.fu.do/api", {"apiKey": os.environ["FUDO_API_KEY"].strip(), "apiSecret": os.environ["FUDO_API_SECRET"].strip()})["token"]
    ventas, inc = ventas_desde(tok, desde)
    sumadas = sin_id = salteadas = retenidas = 0
    dni_cache = {}
    tope = int(cfg.get("topeDia") or 1)
    from google.cloud import firestore

    for v in ventas:
        a = v["attributes"]
        if a.get("saleState") != "CLOSED" or not a.get("closedAt") or not (a.get("total") or 0) > 0:
            continue
        vid = PREFIJO + str(v["id"])
        if db.document(f"ventas/{vid}").get().exists:
            continue
        ide = identificar(v, inc)
        if ide is None:
            salteadas += 1; continue
        if ide is False:
            sin_id += 1; continue
        tel, dni, nombre = ide
        if not tel and dni:
            if dni not in dni_cache:
                d = db.document(f"dni/{dni}").get()
                dni_cache[dni] = d.to_dict().get("tel", "") if d.exists else ""
            tel = dni_cache[dni] or ("D" + dni)
        fecha = datetime.fromisoformat(a["closedAt"].replace("Z", "+00:00"))
        if db.document(f"retenidas/{vid}").get().exists:
            continue
        n_hoy = compras_del_dia(db, tel, fecha)
        if n_hoy >= tope:
            db.document(f"retenidas/{vid}").set({"tel": tel, "nombre": nombre, "monto": round(float(a["total"])), "fecha": fecha, "local": LOCAL,
                "comprasHoy": n_hoy, "detalle": " · ".join(x for x in [a.get("customerName") or "", a.get("comment") or ""] if x)[:200],
                "estado": "pendiente", "creada": firestore.SERVER_TIMESTAMP})
            retenidas += 1
            print(f"{vid}: retenida (ese número ya sumó {n_hoy} compra(s) hoy)"); continue
        r = sumar(db, cfg, tel, float(a["total"]), fecha, vid, nombre)
        if r:
            sumadas += 1
            print(f"{vid}: +{r} pts")
    # Las que el admin autorizó en el panel se suman ahora con las reglas de siempre.
    for d in db.collection("retenidas").where("estado", "==", "aprobada").stream():
        x = d.to_dict()
        r = sumar(db, cfg, x["tel"], float(x["monto"]), x["fecha"], d.id, x.get("nombre") or "")
        d.reference.update({"estado": "sumada", "puntos": r or 0, "sumada": firestore.SERVER_TIMESTAMP})
        print(f"{d.id}: autorizada, +{r} pts")
    est_ref.set({"hasta": ahora, "ultima": ahora, "vistas": len(ventas), "sumadas": sumadas, "sinIdentificar": sin_id, "excluidas": salteadas, "retenidas": retenidas, "pausaHasta": None}, merge=True)
    print(f"Ventas revisadas: {len(ventas)} · sumaron: {sumadas} · sin teléfono ni DNI: {sin_id} · excluidas: {salteadas} · retenidas: {retenidas}")


def compras_del_dia(db, tel, fecha):
    """Cuántas compras ya sumó este número en el mismo día (hora de Argentina), automáticas o cargadas a mano."""
    dia = fecha.astimezone(AR).date()
    n = 0
    for d in db.collection("ventas").where("tel", "==", tel).stream():
        f = (d.to_dict() or {}).get("fecha")
        if hasattr(f, "astimezone") and f.astimezone(AR).date() == dia:
            n += 1
    return n


def sumar(db, cfg, tel, monto, fecha, vid, nombre):
    from google.cloud import firestore

    @firestore.transactional
    def tx_fn(tx):
        s_ref, v_ref = db.document(f"saldos/{tel}"), db.document(f"ventas/{vid}")
        if v_ref.get(transaction=tx).exists:
            return 0
        s = s_ref.get(transaction=tx)
        so = db.document(f"socios/{tel}").get(transaction=tx) if not tel.startswith("D") else None
        saldo = s.to_dict() if s.exists else {"puntos": 0, "gastoMes": {}}
        gm = dict(saldo.get("gastoMes") or {})
        primera = not gm
        ref = (so.to_dict() or {}).get("ref", "") if so is not None and so.exists else ""
        bono = int(cfg["referidos"].get("puntos") or 0)
        paga_ref = primera and ref and ref != tel and bono > 0 and not saldo.get("refPagado")
        r_ref = db.document(f"saldos/{ref}") if paga_ref else None
        rs = r_ref.get(transaction=tx) if r_ref else None
        movs = []
        puntos = saldo.get("puntos") or 0
        ult = saldo.get("ultimaCompra")
        if ult and puntos > 0:
            lim = sumar_meses(ult, cfg.get("vencMeses") or 12)
            if fecha > lim:
                movs.append({"tipo": "vencimiento", "puntos": -puntos, "fecha": lim, "detalle": f"Pasaron {cfg.get('vencMeses') or 12} meses sin compras"})
                puntos = 0
        f_ar = fecha.astimezone(AR)
        nivel = nivel_de(cfg, gasto12(gm, f_ar))
        plus = saldo.get("plusHasta") and saldo["plusHasta"] > fecha
        m_plus = (cfg["plus"].get("mult") or 2) if plus else 1
        dia = (f_ar.weekday() + 1) % 7
        m_dia = float((cfg.get("promos") or {}).get(str(dia)) or 1)
        m_dia = m_dia if m_dia > 1 else 1
        p = round(monto * nivel["pct"] / 100 * m_plus * m_dia)
        mk = mes_key(f_ar); gm[mk] = round(gm.get(mk, 0) + monto)
        nueva_ult = ult if ult and ult > fecha else fecha
        det = f"{nivel['nombre']} {nivel['pct']}%" + (f" ×{m_plus:g} Plus" if m_plus > 1 else "") + (f" ×{m_dia:g} promo {DIAS[dia]}" if m_dia > 1 else "") + " · automático"
        total = puntos + p
        if paga_ref:
            total += bono
            movs.append({"tipo": "regalo", "puntos": bono, "fecha": fecha, "detalle": "Bienvenida por invitación"})
        extra = {"dni": tel[1:], "pendDni": True} if tel.startswith("D") else {}
        datos = {"tel": tel, **extra, "nombre": saldo.get("nombre") or nombre or "", "puntos": round(total), "gastoMes": gm,
                 "ultimaCompra": nueva_ult, "actualizado": firestore.SERVER_TIMESTAMP}
        if paga_ref:
            datos["refPagado"] = True
        tx.set(s_ref, datos, merge=True)
        tx.set(db.document(f"saldos/{tel}/movs/{vid}"), {"tipo": "compra", "puntos": p, "monto": round(monto), "fecha": fecha, "local": LOCAL, "detalle": det, "ventaId": vid, "por": "fudo"})
        for m in movs:
            tx.set(db.collection(f"saldos/{tel}/movs").document(), {**m, "por": "fudo"})
        if paga_ref:
            tx.set(r_ref, {"tel": ref, "puntos": ((rs.to_dict() or {}).get("puntos", 0) if rs and rs.exists else 0) + bono, "actualizado": firestore.SERVER_TIMESTAMP}, merge=True)
            tx.set(db.collection(f"saldos/{ref}/movs").document(), {"tipo": "regalo", "puntos": bono, "fecha": fecha, "detalle": "Invitaste a " + ((so.to_dict() or {}).get("nombre") or "un amigo"), "por": "fudo"})
        tx.set(v_ref, {"tel": tel, "monto": round(monto), "fecha": fecha, "cargado": firestore.SERVER_TIMESTAMP, "por": "fudo"})
        return p + (bono if paga_ref else 0)

    return tx_fn(db.transaction())


if __name__ == "__main__":
    main()
