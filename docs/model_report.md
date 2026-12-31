# Relatório do classificador

Gerado por `python -m app.ml.evaluate`. Modelo: TF-IDF (palavras e n-gramas de caracteres) + regressão
logística, treinado na base sintética `data/demo/tickets_train.csv`.

Todos os arquivos são **dados de demonstração** escritos para este projeto. Os números abaixo medem o
modelo nessas frases; não representam o desempenho em chamados reais de uma empresa.

Como ler os dois números:

- **Holdout** (`tickets_holdout.csv`): escrito depois do último ajuste do treino e nunca usado para
  alterar o modelo ou as frases de treino. É a medida honesta.
- **Desenvolvimento** (`tickets_eval.csv`): na primeira avaliação o modelo acertou 70,8%. Depois disso,
  as frases de treino foram ampliadas olhando os erros; o número atual desse conjunto é otimista.

## Holdout (medida honesta)

**Acurácia:** 77.8% (36 chamados)

```
              precision    recall  f1-score   support

     account      0.857     1.000     0.923         6
     billing      0.667     0.667     0.667         6
cancellation      0.750     0.500     0.600         6
   complaint      0.857     1.000     0.923         6
       sales      0.571     0.667     0.615         6
   technical      1.000     0.833     0.909         6

    accuracy                          0.778        36
   macro avg      0.784     0.778     0.773        36
weighted avg      0.784     0.778     0.773        36

```

| real \ previsto | account | billing | cancellation | complaint | sales | technical |
|---|---|---|---|---|---|---|
| account | 6 | 0 | 0 | 0 | 0 | 0 |
| billing | 0 | 4 | 0 | 0 | 2 | 0 |
| cancellation | 0 | 1 | 3 | 1 | 1 | 0 |
| complaint | 0 | 0 | 0 | 6 | 0 | 0 |
| sales | 0 | 1 | 1 | 0 | 4 | 0 |
| technical | 1 | 0 | 0 | 0 | 0 | 5 |

Erros:

- "O recibo que vocês mandaram está com o meu endereço antigo": real `billing`, previsto `sales`
- "Preciso de um comprovante de quitação para a contabilidade": real `billing`, previsto `sales`
- "O leitor de código de barras não é reconhecido pelo programa": real `technical`, previsto `account`
- "Não tenho mais interesse e quero finalizar o contrato": real `cancellation`, previsto `sales`
- "Peço que não cobrem a próxima mensalidade pois estou saindo": real `cancellation`, previsto `billing`
- "Qual o procedimento para dar baixa no serviço?": real `cancellation`, previsto `complaint`
- "Me passem a tabela de valores atualizada": real `sales`, previsto `billing`
- "É possível incluir suporte prioritário no contrato?": real `sales`, previsto `cancellation`

## Desenvolvimento (otimista)

**Acurácia:** 97.2% (72 chamados)

```
              precision    recall  f1-score   support

     account      0.917     0.917     0.917        12
     billing      1.000     0.917     0.957        12
cancellation      1.000     1.000     1.000        12
   complaint      1.000     1.000     1.000        12
       sales      1.000     1.000     1.000        12
   technical      0.923     1.000     0.960        12

    accuracy                          0.972        72
   macro avg      0.973     0.972     0.972        72
weighted avg      0.973     0.972     0.972        72

```

| real \ previsto | account | billing | cancellation | complaint | sales | technical |
|---|---|---|---|---|---|---|
| account | 11 | 0 | 0 | 0 | 0 | 1 |
| billing | 1 | 11 | 0 | 0 | 0 | 0 |
| cancellation | 0 | 0 | 12 | 0 | 0 | 0 |
| complaint | 0 | 0 | 0 | 12 | 0 | 0 |
| sales | 0 | 0 | 0 | 0 | 12 | 0 |
| technical | 0 | 0 | 0 | 0 | 0 | 12 |

Erros:

- "O boleto que chegou está com o código de barras ilegível": real `billing`, previsto `account`
- "O sistema me desloga sozinho o tempo todo": real `account`, previsto `technical`
