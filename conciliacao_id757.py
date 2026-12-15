# -*- coding: utf-8 -*-
"""
=====================================================================
 CONCILIAÇÃO INTERCOMPANY AP x AR  -  Regras ID757
 Lê os TXT brutos do SAP (FBL1H / FBL5H) e gera a aba Conciliação em TXT.
---------------------------------------------------------------------
 Uso:
   python conciliacao_id757.py
   python conciliacao_id757.py --ap "C:\\pasta\\FBL5H.txt" --ar "C:\\pasta\\FBL1H.txt" --data 01/12/2026

 Requisitos: pip install pandas
=====================================================================
"""
import argparse, io, os, sys, time
from datetime import datetime
import numpy as np
import pandas as pd

# =========================== CONFIGURAÇÃO ===========================
PASTA      = os.path.dirname(os.path.abspath(__file__))
ARQ_1      = os.path.join(PASTA, "FBL1H.txt")   # o script detecta sozinho
ARQ_2      = os.path.join(PASTA, "FBL5H.txt")   # qual arquivo é AP e qual é AR
DATA_BASE  = None        # None = hoje | ou "01/12/2026"
DIAS_FNE   = 30          # Regra 1: RV com mais de 30 dias = Meses anteriores
SEPARADOR  = "\t"        # "\t" = TAB (padrão TXT) | ";" se preferir
DECIMAL    = ","         # vírgula decimal (padrão BR)
ENCODING   = "utf-8-sig" # "cp1252" se o sistema que lê o TXT exigir ANSI
# ====================================================================

# Colunas-chave (nome exato do cabeçalho SAP)
C_DOC, C_REF, C_TIPO = "DocumentNo (BELNR)", "Reference (XBLNR)", "Doc. Type (BLART)"
C_VAL, C_PST = "Company Code Currency Value (CURRVAL_10)", "Pstng Date (BUDAT)"
C_FORN, C_CLI = "Supplier (LIFNR)", "Customer (KUNNR)"
DATAS = ["Pstng Date (BUDAT)", "Doc. Date (BLDAT)", " (NETDT)"]

# Colunas da saída (mesma ordem da aba Conciliação aprovada)
COLS = ["CoCd (BUKRS)", C_DOC, C_TIPO, C_FORN, "Name 1 (LFA1_MCOD1)", C_REF, C_PST,
        " (NETDT)", "Doc. Date (BLDAT)", "Crcy (WAERS)", C_VAL, "Text (SGTXT)",
        "Branch (FILKD)", "NF FBL1H", "Qtd Docs AP", "valor FBL1H", "Customer - AR",
        "FBL5H.Doc. Type", "NF FBL5H", "Qtd Docs AR", "valor FBL5H", "DIF - (1H_5H)",
        "DocumentNo - AR", "FBL5H.Pstng Date", "Dias (Data Base - Pstng AR)", "Status Analise"]


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# --------------------------------------------------------------------
# 1) LEITURA DO TXT SAP
#    - acha a linha de cabeçalho (pode haver linhas antes)
#    - números no padrão BR (1.234,56) e datas dd.mm.aaaa
# --------------------------------------------------------------------
def ler_txt(caminho):
    raw = open(caminho, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            txt = raw.decode(enc)
            if C_DOC in txt:
                break
        except UnicodeError:
            continue
    else:
        sys.exit(f"ERRO: cabeçalho '{C_DOC}' não encontrado em {caminho}")

    linhas = txt.splitlines()
    ini = next(i for i, l in enumerate(linhas) if C_DOC in l)
    df = pd.read_csv(io.StringIO("\n".join(linhas[ini:])), sep="\t", dtype=str,
                     keep_default_na=False, quoting=3)
    df.columns = [c.strip() if c.strip() else c for c in df.columns]
    if " (NETDT)" not in df.columns:            # SAP às vezes perde o espaço
        df = df.rename(columns={"(NETDT)": " (NETDT)"})
    df = df[df[C_DOC].str.strip() != ""]          # remove linhas de total/vazias
    return df


def num_br(s):
    s = s.str.strip().str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    neg = s.str.endswith("-")                     # SAP pode mandar "123,45-"
    s = s.str.rstrip("-")
    v = pd.to_numeric(s, errors="coerce").fillna(0)
    return np.where(neg, -v, v)


# --------------------------------------------------------------------
# 2) fxFormatarNF: "1234-1" -> "000001234-001" | vazio -> Backlog
# --------------------------------------------------------------------
def formatar_nf(s, rotulo_vazio):
    s = s.str.strip()
    p = s.str.split("-", n=1, expand=True).reindex(columns=[0, 1]).fillna("")
    nf = p[0].str.zfill(9) + "-" + p[1].str.zfill(3)
    return nf.where(nf != "000000000-000", rotulo_vazio)


def preparar(df, rotulo):
    df = df.copy()
    df["DocNum"] = pd.to_numeric(df[C_DOC].str.strip(), errors="coerce")
    df["Valor"] = num_br(df[C_VAL])
    df["NF"] = formatar_nf(df[C_REF], rotulo)
    for c in DATAS:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c].str.strip(), format="%d.%m.%Y", errors="coerce")
    return df


# --------------------------------------------------------------------
# 3) Agrupa por NF (valorFBL1N / valorFBL5N):
#    soma arredondada a 1 casa + dados do menor DocumentNo
# --------------------------------------------------------------------
def agrupar(df):
    df = df.sort_values("DocNum", kind="stable")
    g = df.drop_duplicates("NF", keep="first").set_index("NF")
    g["soma"] = df.groupby("NF")["Valor"].sum().round(1)
    g["qtd"] = df.groupby("NF").size()
    return g.reset_index()


# --------------------------------------------------------------------
# 4) Regras de status (macro PASSO005)
# --------------------------------------------------------------------
def aplicar_regras(m, data_base):
    ap = m["valor FBL1H"].fillna(0)
    ar = m["valor FBL5H"].fillna(0)
    dif = m["DIF - (1H_5H)"].fillna(0)
    rv = m["FBL5H.Doc. Type"].fillna("").str.strip().eq("RV")
    dias = (data_base - m["FBL5H.Pstng Date"]).dt.days
    m["Dias (Data Base - Pstng AR)"] = dias

    condicoes = [
        # Regra 1: só existe AR
        (ap == 0) & (ar != 0) & rv & (dias > DIAS_FNE),
        (ap == 0) & (ar != 0) & rv,
        (ap == 0) & (ar != 0),
        # Regra 2: nenhum lado com saldo
        (ap == 0),
        # Regra 3: só existe AP
        (ar == 0) & m["NF FBL1H"].eq("Backlog Carteira AP"),
        (ar == 0) & (ap > 0),
        (ar == 0),
        # Regra 4: os dois lados
        dif.abs() < 0.01,
    ]
    status = [
        "FNE | Meses anteriores |", "FNE | Mes Corrente |", "Backlog de carteira",
        " NF Estornada",
        "Backlog de carteira", "Devolução em aberto", "Contas a pagar em aberto",
        "Aguardando recebimento | Pagamento",
    ]
    m["Status Analise"] = np.select(condicoes, status, "Diferença de Preço")
    return m


# ============================== MAIN ===============================
def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--ap"); pa.add_argument("--ar"); pa.add_argument("--data")
    pa.add_argument("--saida")
    a = pa.parse_args()
    t0 = time.time()

    db = a.data or DATA_BASE
    data_base = pd.Timestamp(datetime.strptime(db, "%d/%m/%Y")) if db else pd.Timestamp.today().normalize()

    # Lê os dois arquivos e identifica AP (tem Supplier) e AR (tem Customer)
    ap = ar = None
    for f in [a.ap or ARQ_1, a.ar or ARQ_2]:
        log(f"Lendo {os.path.basename(f)} ...")
        d = ler_txt(f)
        if C_FORN in d.columns:
            ap = d; log(f"  -> AP (fornecedor): {len(d):,} linhas")
        elif C_CLI in d.columns:
            ar = d; log(f"  -> AR (cliente): {len(d):,} linhas")
    if ap is None or ar is None:
        sys.exit("ERRO: não foi possível identificar AP (Supplier) e AR (Customer) nos arquivos.")

    ap = preparar(ap, "Backlog Carteira AP")
    ar = preparar(ar, "Backlog Carteira AR")

    log("Agrupando por NF e cruzando ...")
    g1, g5 = agrupar(ap), agrupar(ar)
    A = g1.rename(columns={"NF": "NF FBL1H", "soma": "valor FBL1H", "qtd": "Qtd Docs AP"})
    A[C_DOC] = A["DocNum"]
    A[C_VAL] = pd.to_numeric(A["Valor"])
    B = g5[["NF", "DocNum", C_CLI, C_TIPO, C_PST, "soma", "qtd"]].rename(columns={
        "NF": "NF FBL5H", "DocNum": "DocumentNo - AR", C_CLI: "Customer - AR",
        C_TIPO: "FBL5H.Doc. Type", C_PST: "FBL5H.Pstng Date",
        "soma": "valor FBL5H", "qtd": "Qtd Docs AR"})
    m = A.merge(B, left_on="NF FBL1H", right_on="NF FBL5H", how="outer")
    m["DIF - (1H_5H)"] = (m["valor FBL1H"] + m["valor FBL5H"]).round(0)

    m = aplicar_regras(m, data_base)
    for c in COLS:
        if c not in m.columns:
            m[c] = ""
    m = m.sort_values(["Status Analise", "NF FBL1H", "NF FBL5H"])[COLS]

    # Inteiros sem ".0" (documentos, quantidades, dias)
    for c in [C_DOC, "DocumentNo - AR", "Qtd Docs AP", "Qtd Docs AR", "Dias (Data Base - Pstng AR)"]:
        m[c] = pd.to_numeric(m[c], errors="coerce").astype("Int64")

    # Resumo no console
    print("\n" + m["Status Analise"].value_counts().to_string() + f"\nTOTAL NFs: {len(m):,}\n")

    # ---------------- Saída: somente TXT da aba Conciliação ----------------
    nome = a.saida or os.path.join(PASTA, f"Conciliacao_ID757_")
    log("Gravando TXT ...")
    m.to_csv(nome + ".txt", sep=SEPARADOR, decimal=DECIMAL, index=False,
             encoding=ENCODING, date_format="%d/%m/%Y")
    log(f"TXT gerado: {nome}.txt")
    log(f"Concluído em {time.time() - t0:,.0f}s")


if __name__ == "__main__":
    main()
