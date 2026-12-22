from extracao import dataframes
import pandas as pd
import numpy as np
import holidays
from datetime import date, timedelta

# ------------------------------------ Função auxiliar --------------------------------

def prevendo_data(
    parcelas: pd.DataFrame,
    data_inicial: date = date(2026, 1, 1),
    data_final: date = date(2027, 12, 31),
) -> pd.Series:
    '''
    Essa função calcula de forma vetorizada a data prevista de pagamento para cada linha de `parcelas`,
    retornando uma Series com dtype datetime64[ns].
    '''
    anos = list(range(data_inicial.year, data_final.year + 1))
    feriados_br = set(holidays.Brazil(years=anos).keys())

    num_dias = (data_final - data_inicial).days + 1
    dias_uteis_list = [
        d
        for i in range(num_dias)
        if (d := data_inicial + timedelta(days=i)).weekday() < 5 and d not in feriados_br
    ]

    # Array ordenado em datetime64[ns] para busca binária rápida
    du_array = pd.to_datetime(dias_uteis_list).to_numpy(dtype="datetime64[ns]")

    # Cálculo vetorizado nas colunas de `parcelas`
    capture_dt = pd.to_datetime(parcelas["capture_date"]).to_numpy(dtype="datetime64[ns]")
    first_days = parcelas["first_settlement_days"].to_numpy(dtype="timedelta64[D]")
    parcela_num = parcelas["parcela"].to_numpy(dtype="int64")
    interval_days = parcelas["interval_days"].to_numpy(dtype="int64")

    total_dias_credito = first_days + ((parcela_num - 1) * interval_days).astype("timedelta64[D]")
    data_alvo_credito = capture_dt + total_dias_credito

    # Próximo dia útil estritamente maior que `data_alvo_credito` (side='right')
    idx = np.searchsorted(du_array, data_alvo_credito, side="right")

    fora_do_range = idx >= len(du_array)
    idx_seguro = np.clip(idx, 0, max(len(du_array) - 1, 0))
    proximo_du_credito = du_array[idx_seguro].astype("datetime64[ns]")
    if np.any(fora_do_range):
        proximo_du_credito = np.where(fora_do_range, np.datetime64("NaT"), proximo_du_credito)

    data_base_outros = (capture_dt + first_days).astype("datetime64[ns]")

    is_credito = (parcelas["payment_method"] == "CREDIT").to_numpy()
    return pd.Series(
        np.where(is_credito, proximo_du_credito, data_base_outros),
        index=parcelas.index,
        dtype="datetime64[ns]",
    )

# --------------------------------------- Função Principal --------------------------------------
def transformar(gateway, taxas, prazos, adquirentes, estabelecimentos):
    ''' 
    Essa função recebe um conjunto de 5 dataframes: gateway, taxas, prazos, adquirentes, estabelecimentos, 
    faz toda a transformação

    E retorna uma tripla com 3 dataframes de reconciliação: atrasos, a_receber e a_pagar
    '''
    # ----------------------- 1. Tratando DUPLICADOS e VALORES AUSENTES -------------------------------

    # 1.1. Removendo linhas duplicadas expliscitas do DataFrame adquirentes e redefinindo o índice
    adquirentes = adquirentes.drop_duplicates().reset_index(drop=True) 

    # 1.2. Removendo as linhas duplicadas impliscitas no DataFrame adquirentes com base nas colunas 'transaction_id' e 'installment_number', que 
    # não foram extornadas, isto é, installment_number diferente de zero.
    mask = (adquirentes.duplicated(subset=['transaction_id', 'installment_number'])) & (adquirentes['installment_number'] != 0)
    adquirentes = adquirentes[~mask].reset_index(drop=True)

    # 1.3. Recuperando os valores ausentes da coluna 'merchant_id' do dataframe adquirentes, 
    # cruzando os dataframes gateway e adquirentes pela coluna transiction_id:
    # Selecionando as linhas do DataFrame adquirentes onde o merchant_id está ausente
    ausentes_merchant_id_adquirentes = adquirentes[adquirentes['merchant_id'].isna()] 
    # Recuperando os merchant_ids ausentes cruzando com o DataFrame gateway
    recuperacao_merchant_id = ausentes_merchant_id_adquirentes.merge(gateway, on='transaction_id', how='inner')
    recuperacao_merchant_id = recuperacao_merchant_id[['transaction_id', 'merchant_id_x', 'merchant_id_y']].rename(columns={'merchant_id_x': 'merchant_id_adquirentes', 'merchant_id_y': 'merchant_id_gateway'})
    # Substituindo os merchant_ids ausentes no DataFrame adquirentes pelos valores recuperados do DataFrame gateway
    adquirentes.loc[adquirentes['merchant_id'].isna(), 'merchant_id'] = adquirentes.loc[adquirentes['merchant_id'].isna(), 'transaction_id'].map(recuperacao_merchant_id.set_index('transaction_id')['merchant_id_gateway'])


    # ------------------ 2. Calculando o VALOR ESPERADO da RECONCILIAÇÃO: ----------------------

    # 2.1. Separando os dados da compra que precisaremos para calcular o valor esperado da reconciliação:
    compras = gateway[['transaction_id', 'amount', 'payment_method', 'card_brand',
                        'installments', 'acquirer_id', 'capture_date', 'status', 'merchant_id']]

    # 2.2. Descobrindo de que tipo de loja se trata:
    colunas = ['merchant_id', 'merchant_name', 'merchant_category', 'state',
            'onboarding_date']
    compras = compras.merge(
        estabelecimentos[colunas],
        on='merchant_id',
        how = 'left'
    )

    # 2.3. Encontrando a Taxa certa:
    colunas = ['acquirer_id', 'payment_method', 'merchant_category']
    compras = compras.merge(
        taxas[['acquirer_id', 'payment_method', 'merchant_category', 'fee_percentage', 'fixed_fee', 'effective_start_date', 'effective_end_date']],
        on=colunas,
        how='left'
    )
    compras = compras.drop_duplicates(subset='transaction_id').reset_index(drop=True)
    # Se capture_date cair antes de onboarding_date, a taxa é fee_percentage;
    #  Caso o contrário, a taxa é fee_percentage + fixed_fee:
    compras['taxa'] = compras.apply(
        lambda x: x['fee_percentage'] if (x['capture_date'] < x['onboarding_date']) else (x['fee_percentage'] + x['fixed_fee']),
        axis = 1
    )
    compras['taxa'] = compras['taxa'].fillna(0)

    # 2.4. Dividindo as compras em parcelas para cada transação:
    # Criando o dataframe das parcelas
    parcelas = compras.copy()
    # Nomeando cada parcela da transação, de 1 até "installments"
    parcelas["parcela"] = parcelas["installments"].apply(lambda n: list(range(1, int(n) + 1))) 
    parcelas = parcelas.explode("parcela", ignore_index=True)
    # O resto irá para a primeira parcela, as demais parcelas serão inteiras
    parcelas['primeira_parcela'] = parcelas.apply(
        lambda x: x['amount'] if (x['installments'] == 1) else (
            ((x['amount'] - (x['amount'] % x['installments'])) / x['installments']) + (x['amount'] % x['installments']) 
        ), axis=1
    )
    parcelas['demais_parcelas'] = (parcelas['amount'] - parcelas['primeira_parcela']) / (parcelas['installments'] - 1)
    # Calculando o valor bruto esperado de cada parcela
    parcelas['bruto_esperado'] = parcelas.apply(
        lambda x: x['primeira_parcela'] if (x['parcela'] == 1) else (x['demais_parcelas'])
        , axis=1
    )
    parcelas = parcelas.drop(columns=['installments','primeira_parcela','demais_parcelas'])

    # 2.5. Calculando a taxa e o líquido esperados de cada parcela:
    # Taxa em percentual, e taxa esperada em moeda local (BRL)
    parcelas['taxa_esperada'] = (parcelas['bruto_esperado'] * parcelas['taxa'] / 100).round(2)  
    # líquido esperado de cada parcela:
    parcelas['liquido_esperado'] = parcelas['bruto_esperado'] - parcelas['taxa_esperada']

    # 2.6. Descobrindo quando cada parcela deve chegar (Data prevista):
    # Encontrando a data prevista de cada parcela:
    parcelas = parcelas.merge(
        prazos,
        on = ['acquirer_id', 'payment_method'],
        how = 'left'
    )
    parcelas = parcelas.drop_duplicates(subset=['transaction_id', 'parcela'])
    # Aplicando a função <prevendo_data()> para encontrar a data prevista de cada parcela:
    parcelas['data_prevista'] = prevendo_data(parcelas)
    parcelas['data_prevista'] = parcelas['data_prevista'].dt.to_period('D')
    # Selecionando apenas as colunas de interesse:
    colunas = ['transaction_id', 'parcela', 'bruto_esperado', 'taxa_esperada', 'liquido_esperado', 'data_prevista',
                'acquirer_id', 'merchant_category', 'merchant_name', 'payment_method', 'state']
    parcelas = parcelas[colunas]

    # --------------------- 3. RECONCILIANDO o Gateway com os Adquirentes: -------------------------

    # Unindo adquirentes com parcelas, para mapear os furos financeiros nas parcelas:
    adquirentes = adquirentes.rename(columns={'installment_number':'parcela'})
    retirar_colunas = ['acquirer_id','payment_method','settlement_batch_id','currency', 'merchant_id',
        'transaction_date', 'gross_amount', 'fee_percentage', 'fee_amount', 'installments', 'refund_amount',
        'adjustment_amount']
    reconciliacao_adquirentes = parcelas.merge(
        adquirentes.drop(columns=retirar_colunas),
        on = ['transaction_id','parcela'],
        how = 'left'
    )
    reconciliacao_adquirentes = reconciliacao_adquirentes.drop_duplicates(subset=['transaction_id','parcela']).reset_index(drop=True)
    # Filtrando as linhas de reconciliacao_adquirentes para datas previstas não ausentes:
    mask = (~reconciliacao_adquirentes['data_prevista'].isna())
    reconciliacao_adquirentes = reconciliacao_adquirentes[mask]

    # 3.1. Verificando as liquidações atrasadas em aberto que já deveriam ter sido recebidas (`liquidacoes_atrasadas`):
    df = reconciliacao_adquirentes.copy()
    for col in ['data_prevista', 'report_date', 'settlement_date']:
        if pd.api.types.is_period_dtype(df[col]):
            df[col] = df[col].dt.to_timestamp()
        else:
            df[col] = pd.to_datetime(df[col], errors='coerce')
    reconciliacao = df.dropna(subset=['report_date', 'settlement_date'])
    atrasos = reconciliacao[
        (reconciliacao['data_prevista'] < reconciliacao['report_date']) &
        (reconciliacao['data_prevista'] < reconciliacao['settlement_date'])
    ]
    atrasos = atrasos[['transaction_id','parcela','liquido_esperado','data_prevista',
                    'settlement_date','acquirer_id','merchant_category','merchant_name','payment_method','state']]

    # 3.2. Verificando valores líquidos que deveriam ter sido recebidos (`liquido_a_receber`):
    # selecionando apenas os pagamentos em dia:
    df_2 = reconciliacao_adquirentes.copy()
    for col in ['data_prevista', 'report_date', 'settlement_date']:
        if pd.api.types.is_period_dtype(df_2[col]):
            df_2[col] = df_2[col].dt.to_timestamp()
        else:
            df_2[col] = pd.to_datetime(df_2[col], errors='coerce')
    reconciliacao = df_2.dropna(subset=['report_date', 'settlement_date'])
    em_dia = reconciliacao[
        (reconciliacao['data_prevista'] >= reconciliacao['settlement_date'])
    ]
    em_dia = em_dia[['transaction_id','parcela','liquido_esperado','net_amount','data_prevista','settlement_date','acquirer_id','merchant_category','merchant_name','payment_method','state']]
    # Calculando a diferença entre o liquido esperado e o liquido recebido da adquirente
    em_dia['diferenca_liquidos'] = em_dia['liquido_esperado'] - em_dia['net_amount']
    # Se a diferença for positiva, significa dinheiro a ser recebido da adquirente; se a diferença for negativa,
    # significa dinheiro a ser pago para a adquirente:
    a_receber = em_dia[em_dia['diferenca_liquidos'] > 0]
    a_receber = a_receber[['transaction_id','parcela','diferenca_liquidos','settlement_date','acquirer_id','merchant_category','merchant_name','payment_method','state']].rename(columns={'diferenca_liquidos':'a_receber'})
    a_pagar = em_dia[em_dia['diferenca_liquidos'] < 0].copy()
    a_pagar['diferenca_liquidos'] = a_pagar['diferenca_liquidos'].round(2) * (-1)
    a_pagar = a_pagar[a_pagar['diferenca_liquidos'] != 0]
    a_pagar = a_pagar[['transaction_id','parcela','diferenca_liquidos','settlement_date','acquirer_id',
                    'merchant_category','merchant_name','payment_method','state']].rename(columns={'diferenca_liquidos':'a_pagar'})

    return atrasos, a_receber, a_pagar


# -------------------------------------- Aplicação: --------------------------------------

# Variáveis 
gateway = dataframes[0]
taxas = dataframes[1]
prazos = dataframes[2]
adquirentes = dataframes[3]
estabelecimentos = dataframes[4]

reconciliar = transformar(gateway, taxas, prazos, adquirentes, estabelecimentos)