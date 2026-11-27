# Design — validação visual HTML

Após carregamento de fontes e imagens e correção de contraste, o Chromium coleta geometria de trechos de texto visíveis. A análise detecta sobreposições entre trechos independentes e cortes por viewport ou ancestrais com overflow restritivo; elementos decorativos e fundos não são comparados como texto. Uma assinatura geométrica grosseira identifica três ou mais slides consecutivos com estruturas quase idênticas. São heurísticas, não uma avaliação estética completa.

O renderizador retorna diagnósticos genéricos por slide, sem conteúdo textual. O grafo realiza uma retentativa visual independente e passa o diagnóstico ao gerador. Se persistir, entrega o último resultado renderizado e acrescenta aviso na resposta do assistente. Falhas reais de renderização continuam seguindo o fluxo anterior. A análise não altera o fluxo estruturado.
