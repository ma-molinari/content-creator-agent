# Imagens em vários slides

## Requisitos

- IMG-01: interpretar pedidos de imagens em vários slides, inclusive slides específicos ou todos; em criações genéricas, escolher alguns slides automaticamente.
- IMG-02: selecionar fotos distintas, preservar créditos e fotos existentes nos demais slides.
- IMG-03: aplicar resultados disponíveis e informar números dos slides em que a busca falhou; preservar seus fundos anteriores.
- IMG-04: preservar histórico e formato V3, além de permitir criação sem imagens quando solicitado.

## Decisões

Confirmadas pelo usuário: aplicar resultados parciais e informar faltas; em novos carrosséis escolher alguns slides automaticamente. As buscas ocorrem sequencialmente para evitar fotos repetidas e limitar concorrência. Falhas de serviço são reportadas por slide. A seleção envolve chamadas adicionais ao Unsplash e ao modelo de visão.
