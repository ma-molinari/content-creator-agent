# Migração para Unsplash

Escopo aprovado pelo usuário em 24/11/2026: carregar novas fotos pelo Unsplash, manter slides finais no S3 e preservar posts antigos.

## Requisitos

- UNS-01: substituir busca Openverse por Unsplash com Access Key somente no worker, timeout, limite de tamanho e tratamento de falhas.
- UNS-02: registrar download apenas da fotografia selecionada; conservar URLs com ixid e links de atribuição com UTM.
- UNS-03: manifestos V3 aceitam URLs HTTPS do CDN Unsplash; originais remotos não são copiados para S3. Renderização carrega essas URLs; JPEGs e snapshots continuam no S3.
- UNS-04: preservar leitura e edição de versões existentes com assets S3 e créditos CC0, sem migração destrutiva.
- UNS-05: mostrar fotógrafo, perfil e Unsplash nos créditos; documentar configuração e limites operacionais.

## Design

Manter mapa assetId → string em assets.json, permitindo URLs apenas em V3. API valida domínio, protocolo e formato antes de herdar fontes e publicar; worker aplica a mesma restrição. Fontes S3 continuam copiadas como antes. Renderizador recebe bytes locais ou URL autorizada e permite somente URLs remotas exatas, sem redirecionamentos. Créditos V3 admitem licença unsplash e creatorUrl opcional para compatibilidade CC0.

Sem novas dependências, migrações de banco ou alteração de flags existentes. Falhas de imagens opcionais conservam fallback; edição nunca publica substituição incompleta. Edições de fotos remotas dependem da disponibilidade do CDN; slides históricos continuam disponíveis no S3.

Referência: https://unsplash.com/documentation e https://help.unsplash.com/en/articles/2511245-unsplash-api-guidelines.
