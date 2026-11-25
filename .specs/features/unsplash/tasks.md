# Tarefas — Unsplash

Status: concluído. Autorização: escopo confirmado pelo usuário.
Execução sequencial: T1 → T2 → T3 → T4 → T5. Sem delegação.

- [x] T1 (UNS-03/04): ampliar validação do manifesto e créditos na API, com testes de compatibilidade e URLs maliciosas. Arquivos: storage/asset_manifest.go, chat/asset_manifest.go, jobs/structured_complete.go, jobs/structured_document_v3.go e testes. Verificar: go test ./internal/storage ./internal/chat ./internal/jobs. Commit: feat(api): aceite fontes Unsplash nos posts V3.
- [x] T2 (UNS-01/02): cliente Unsplash e configuração privada, substituindo cliente Openverse e testes. Arquivos: worker/app/unsplash.py, config.py, .env.example, testes do cliente. Verificar: pytest tests/test_unsplash.py. Commit: feat(worker): integre busca e registro de uso no Unsplash.
- [x] T3 (UNS-02/03/04/05): integrar seleção, créditos, manifesto remoto, renderização e publicação; atualizar testes e ensaio Docker. Arquivos: stock_selection.py, stock_pipeline.py, post_document_v3.py, immutable_assets.py, structured_render.py, structured_upload.py, nodes/structured_pipeline_v3.py, main.py e testes relacionados. Verificar: suíte pytest e smoke Chromium. Commit: feat(worker): renderize fotos Unsplash sem persistir originais no S3.
- [x] T4 (UNS-05): atualizar atribuição visual e documentação. Arquivos: AppShell.tsx e teste, docs/INTEGRATIONS.md, docs/RUNBOOK.md. Verificar: npm test e npm run build. Commit: docs(unsplash): documente configuração e atualize atribuição.
- [x] T5 (todos): revisão integrada, testes de regressão e registro de limitações em STATE.md e tasks.md. Verificar: suites Go, Python, web e diff. Commit: docs(spec): registre validação da migração Unsplash.


## Validação — 24/11/2026

- API: `go test ./...` aprovado (servidores HTTP locais executados fora do sandbox).
- Worker: 378 testes aprovados, 1 ignorado por exigir endpoint LocalStack opt-in; Python 3.12 e Chromium reais em container descartável, com chamadas externas simuladas.
- Web: 24 testes aprovados; `npm run build` aprovado.
- Ensaio `python tests/docker_hybrid/run_v3.py`: aprovado com PostgreSQL, LocalStack e Chromium; LLM e Unsplash simulados. Verificou manifesto remoto, ausência de upload dos originais, seleção, edição, conflitos, fallback e imutabilidade do histórico.
- `git diff --check`: aprovado.

Não executadas chamadas ao Unsplash real nem deploy. Configurar UNSPLASH_ACCESS_KEY no worker e atualizar API/workers juntos antes de usar novos snapshots. A preservação de imagens CC0 existentes foi verificada nos testes de cópia de assets, contrato e edição do worker; não foi feita migração de dados reais.

Ambiente local: PowerShell não instalado; terminal disponível zsh. Python local padrão 3.9 incompatível com anotações já existentes do projeto; validação final executada com Python 3.12 do Docker. A primeira execução ampla no container precisou preservar o caminho de fixtures do monorepo; depois disso foram atualizadas duas fixtures de pipeline para a autenticação Unsplash e a suíte passou.


## Validação real — 25/11/2026

Serviços API, worker e web reconstruídos no ambiente local existente; banco preservado e portas mantidas (API 53810, web 53811). Access Key lida do env_file do worker, sem divulgação nos logs.

- Busca real Unsplash retornou 3 candidatas válidas.
- Criação real com LLM, Unsplash, Chromium e S3 concluída; JPEG de 464.995 bytes na segunda execução. Manifesto e HTML referenciam CDN com ixid; nenhum original no prefixo assets/.
- Edição de título concluída mantendo exatamente a mesma URL de foto no manifesto.
- Snapshot anterior permaneceu byte a byte inalterado; ZIPs das duas versões validados.
- Chats de teste removidos. Contas sintéticas de teste permanecem, pois a aplicação não oferece endpoint de exclusão de conta.

A edição revelou ambiguidade anterior no prompt de planejamento: a instrução genérica de usar slide 1 induzia action=none com slide_number=1 quando o usuário pedia preservar a foto. O contrato exige null nesse caso. Corrigidas instruções e feedback de retry; acrescentado teste de regressão. Cinco testes de planejamento aprovados; edição real do mesmo post concluída em aproximadamente 10 segundos após a correção. O diagnóstico temporário de stack foi removido.
