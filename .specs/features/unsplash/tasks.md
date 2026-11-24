# Tarefas — Unsplash

Status: em execução. Autorização: escopo confirmado pelo usuário.
Execução sequencial: T1 → T2 → T3 → T4 → T5. Sem delegação.

- [ ] T1 (UNS-03/04): ampliar validação do manifesto e créditos na API, com testes de compatibilidade e URLs maliciosas. Arquivos: storage/asset_manifest.go, chat/asset_manifest.go, jobs/structured_complete.go, jobs/structured_document_v3.go e testes. Verificar: go test ./internal/storage ./internal/chat ./internal/jobs. Commit: feat(api): aceite fontes Unsplash nos posts V3.
- [ ] T2 (UNS-01/02): cliente Unsplash e configuração privada, substituindo cliente Openverse e testes. Arquivos: worker/app/unsplash.py, config.py, .env.example, testes do cliente. Verificar: pytest tests/test_unsplash.py. Commit: feat(worker): integre busca e registro de uso no Unsplash.
- [ ] T3 (UNS-02/03/04/05): integrar seleção, créditos, manifesto remoto, renderização e publicação; atualizar testes e ensaio Docker. Arquivos: stock_selection.py, stock_pipeline.py, post_document_v3.py, immutable_assets.py, structured_render.py, structured_upload.py, nodes/structured_pipeline_v3.py, main.py e testes relacionados. Verificar: suíte pytest e smoke Chromium. Commit: feat(worker): renderize fotos Unsplash sem persistir originais no S3.
- [ ] T4 (UNS-05): atualizar atribuição visual e documentação. Arquivos: AppShell.tsx e teste, docs/INTEGRATIONS.md, docs/RUNBOOK.md. Verificar: npm test e npm run build. Commit: docs(unsplash): documente configuração e atualize atribuição.
- [ ] T5 (todos): revisão integrada, testes de regressão e registro de limitações em STATE.md e tasks.md. Verificar: suites Go, Python, web e diff. Commit: docs(spec): registre validação da migração Unsplash.
