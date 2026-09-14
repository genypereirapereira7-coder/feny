# Typebot Builder — o editor onde os fluxos do agente são montados.
#
# Só o FROM, sem nada por cima: a imagem oficial sobe sozinha, sem nenhum
# serviço de armazenamento externo. O arquivo existe pra o Railway construir o
# serviço a partir deste repositório — e não de um template com dependências
# extras — e pra a versão ficar registrada no Git em vez de escolhida num
# clique.
#
# Builder e viewer TÊM que estar na mesma versão: os dois leem e migram o mesmo
# banco, e versões diferentes discordam do formato das tabelas.
#
# `latest` só até o primeiro deploy dar certo. Depois, troque pela versão que
# funcionou (a aba Deployments do Railway mostra qual foi puxada): `latest`
# muda sozinho a cada publicação do Typebot, e um redeploy qualquer traria uma
# versão nova, com migração de banco que ninguém pediu.
ARG TYPEBOT_VERSION=latest
FROM baptistearno/typebot-builder:${TYPEBOT_VERSION}
