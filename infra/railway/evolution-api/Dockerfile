# Evolution API — a ponte entre o WhatsApp e o Typebot.
#
# A imagem oficial mudou de nome na série 2.x: era `atendai/evolution-api` e
# passou a ser publicada como `evoapicloud/evolution-api`. Se o build falhar
# dizendo que a imagem não existe, troque a linha do FROM pela outra.
#
# `latest` só até o primeiro deploy dar certo; depois fixe a versão que
# funcionou — pelo mesmo motivo do Typebot: redeploy não deveria trazer
# versão nova sem ninguém pedir.
ARG EVOLUTION_VERSION=latest
FROM evoapicloud/evolution-api:${EVOLUTION_VERSION}
