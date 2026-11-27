# Validação visual do gerador HTML

## Problema e objetivo

Os slides HTML podem conter textos sobrepostos ou cortados e composições excessivamente repetitivas, mesmo quando passam pelas verificações estáticas. Melhorar a detecção e verificar a integração visual de uma foto fornecida pelo cliente no fluxo HTML atual.

## Requisitos

- **VIS-01:** Quando o Chromium renderizar um slide, identificar colisões relevantes entre textos e cortes de conteúdo textual, preservando sobreposições intencionais de fundo e destaques legíveis.
- **VIS-02:** Quando um carrossel apresentar repetição visual significativa entre slides, produzir diagnóstico acionável; não confundir identidade visual consistente com repetição indevida.
- **VIS-03:** Quando houver diagnóstico, disponibilizar informação específica para correção na geração. O sistema deverá tentar corrigir automaticamente e, se o problema persistir, concluir com aviso visível ao usuário.
- **VIS-04:** Verificar com uma foto de teste que um anexo exigido aparece no slide renderizado, sem distorção ou perda do elemento principal; registrar as limitações do ensaio. Usar uma imagem de teste disponível no repositório ou em seus artefatos locais e registrar sua origem e adequação.
- **VIS-05:** Cobrir com testes automatizados casos de colisão, corte, sobreposição legítima, diversidade e repetição, além do fluxo de anexo. Evitar expor conteúdo ou dados de usuários nos logs.

## Limites

O escopo é o gerador HTML atual; o fluxo estruturado, geração automática de fotos e remoção automática de fundo estão fora do escopo. Heurísticas de layout não podem garantir julgamento estético nem detecção perfeita.

## Aceitação

Os testes devem demonstrar os comportamentos acima, incluindo exemplos sem falsos positivos conhecidos. O ensaio visual deve apresentar os slides produzidos e identificar se usa LLM real, renderizador real e serviços simulados ou reais.
