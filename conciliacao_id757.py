# -*- coding: utf-8 -*-
"""
CONCILIACAO INTERCOMPANY AP x AR - Regras ID757
Le TXT SAP FBL1H/FBL5H e gera TXT de conciliacao.
Uso:
  python conciliacao_id757.py
  python conciliacao_id757.py --ap FBL1H.txt --ar FBL5H.txt --data 01/12/2026 --saida resultado
Dependencias: pandas, numpy
"""
import argparse
import io
import os
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd

# CONFIGURACAO
PASTA = os.path.dirname(os.path.abspath(__file__))
ARQ_1 = os.path.join(PASTA, "FBL1H.txt")
ARQ_2 = os.path.join(PASTA, "FBL5H.txt")
DATA_BASE = None
DIAS_FNE = 30
SEPARADOR = "\t"
DECIMAL = ","
ENCODING = "utf-8-sig"

# CABECALHOS SAP
C_DOC = "DocumentNo (BELNR)"
C_REF = "Reference (XBLNR)"
C_TIPO = "Doc. Type (BLART)"
C_VAL = "Company Code Currency Value (CURRVAL_10)"
C_PST = "Pstng Date (BUDAT)"
C_FORN = "Supplier (LIFNR)"
C_CLI = "Customer (KUNNR)"
DATAS = ["Pstng Date (BUDAT)", "Doc. Date (BLDAT)", " (NETDT)"]

COLS = [
    "CoCd (BUKRS)", C_DOC, C_TIPO, C_FORN, "Name 1 (LFA1_MCOD1)",
    C_REF, C_PST, " (NETDT)", "Doc. Date (BLDAT)", "Crcy (WAERS)",
    C_VAL, "Text (SGTXT)", "Branch (FILKD)", "NF FBL1H", "Qtd Docs AP",
    "valor FBL1H", "Customer - AR", "FBL5H.Doc. Type", "NF FBL5H",
    "Qtd Docs AR", "valor FBL5H", "DIF - (1H_5H)", "DocumentNo - AR",
    "FBL5H.Pstng Date", "Dias (Data Base - Pstng AR)", "Status Analise",
]


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def ler_txt(caminho):
    with open(caminho, "rb") as arquivo:
        raw = arquivo.read()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            txt = raw.decode(enc)
            if C_DOC in txt:
                break
        except UnicodeError:
            continue
    else:
        raise ValueError(f"Cabeçalho '{C_DOC}' não encontrado em {caminho}")

    linhas = txt.splitlines()
    ini = next(i for i, linha in enumerate(linhas) if C_DOC in linha)
    df = pd.read_csv(
        io.StringIO("\n".join(linhas[ini:])),
        sep="\t", dtype=str, keep_default_na=False, quoting=3,
    )
    df.columns = [c.strip() if c.strip() else c for c in df.columns]
    if " (NETDT)" not in df.columns:
        df = df.rename(columns={"(NETDT)": " (NETDT)"})
    df = df[df[C_DOC].str.strip() != ""]
    return df


def num_br(s):
    s = s.str.strip().str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    neg = s.str.endswith("-")
    s = s.str.rstrip("-")
    v = pd.to_numeric(s, errors="coerce").fillna(0)
    return np.where(neg, -v, v)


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


def agrupar(df):
    df = df.sort_values("DocNum", kind="stable")
    g = df.drop_duplicates("NF", keep="first").set_index("NF")
    g["soma"] = df.groupby("NF")["Valor"].sum().round(1)
    g["qtd"] = df.groupby("NF").size()
    return g.reset_index()


def aplicar_regras(m, data_base):
    ap = m["valor FBL1H"].fillna(0)
    ar = m["valor FBL5H"].fillna(0)
    dif = m["DIF - (1H_5H)"].fillna(0)
    rv = m["FBL5H.Doc. Type"].fillna("").str.strip().eq("RV")
    dias = (data_base - m["FBL5H.Pstng Date"]).dt.days
    m["Dias (Data Base - Pstng AR)"] = dias

    condicoes = [
        (ap == 0) & (ar != 0) & rv & (dias > DIAS_FNE),
        (ap == 0) & (ar != 0) & rv,
        (ap == 0) & (ar != 0),
        (ap == 0),
        (ar == 0) & m["NF FBL1H"].eq("Backlog Carteira AP"),
        (ar == 0) & (ap > 0),
        (ar == 0),
        dif.abs() < 0.01,
    ]
    status = [
        "FNE | Meses anteriores |", "FNE | Mes Corrente |", "Backlog de carteira",
        " NF Estornada", "Backlog de carteira", "Devolução em aberto",
        "Contas a pagar em aberto", "Aguardando recebimento | Pagamento",
    ]
    m["Status Analise"] = np.select(condicoes, status, "Diferença de Preço")
    return m


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ap")
    parser.add_argument("--ar")
    parser.add_argument("--data")
    parser.add_argument("--saida")
    args = parser.parse_args()
    inicio = time.time()

    db = args.data or DATA_BASE
    data_base = (
        pd.Timestamp(datetime.strptime(db, "%d/%m/%Y"))
        if db else pd.Timestamp.today().normalize()
    )

    ap = ar = None
    for caminho in [args.ap or ARQ_1, args.ar or ARQ_2]:
        log(f"Lendo {os.path.basename(caminho)} ...")
        df = ler_txt(caminho)
        if C_FORN in df.columns:
            ap = df
            log(f" -> AP (fornecedor): {len(df):,} linhas")
        elif C_CLI in df.columns:
            ar = df
            log(f" -> AR (cliente): {len(df):,} linhas")

    if ap is None or ar is None:
        raise ValueError("Não foi possível identificar AP (Supplier) e AR (Customer).")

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
        "soma": "valor FBL5H", "qtd": "Qtd Docs AR",
    })
    m = A.merge(B, left_on="NF FBL1H", right_on="NF FBL5H", how="outer")
    m["DIF - (1H_5H)"] = (m["valor FBL1H"] + m["valor FBL5H"]).round(0)
    m = aplicar_regras(m, data_base)

    for coluna in COLS:
        if coluna not in m.columns:
            m[coluna] = ""
    m = m.sort_values(["Status Analise", "NF FBL1H", "NF FBL5H"])[COLS]

    for coluna in [C_DOC, "DocumentNo - AR", "Qtd Docs AP", "Qtd Docs AR", "Dias (Data Base - Pstng AR)"]:
        m[coluna] = pd.to_numeric(m[coluna], errors="coerce").astype("Int64")

    print("\n" + m["Status Analise"].value_counts().to_string() + f"\nTOTAL NFs: {len(m):,}\n")

    prefixo = args.saida or os.path.join(PASTA, "Conciliacao_ID757_")
    log("Gravando TXT ...")
    m.to_csv(prefixo + ".txt", sep=SEPARADOR, decimal=DECIMAL,
             index=False, encoding=ENCODING, date_format="%d/%m/%Y")
    log(f"TXT gerado: {prefixo}.txt")
    log(f"Concluído em {time.time() - inicio:,.0f}s")


if __name__ == "__main__":
    main()
