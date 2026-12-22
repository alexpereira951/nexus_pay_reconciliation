from pathlib import Path
import sqlite3
from transformacao import reconciliar

atrasos, a_receber, a_pagar = reconciliar

tabelas = {
    "atrasos": atrasos,
    "a_receber": a_receber,
    "a_pagar": a_pagar,
}

db_path = Path(__file__).resolve().parent / "banco.db"

with sqlite3.connect(db_path) as conn:
    for nome_tabela, df in tabelas.items():
        df.to_sql(nome_tabela, conn, if_exists="replace", index=False)
        print(f'Tabela {nome_tabela} Salva com sucesso no banco.db do SQlite3')