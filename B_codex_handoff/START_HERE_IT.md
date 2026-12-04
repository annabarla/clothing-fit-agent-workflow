# Come usare questo pacchetto

Hai scelto l'architettura B e la verifica automatica delle previsioni di A3. Il sistema non è ancora stato implementato o eseguito: questo pacchetto contiene le istruzioni per costruirlo.

## Primo passaggio: prepara la cartella

1. Estrai lo ZIP.
2. Metti la cartella `B_codex_handoff` dentro il tuo progetto `my-analysis`, accanto a `AGENTS.md`, `plan.md`, `data` e `src`.
3. Conserva il dataset originale in `data/raw/renttherunway_final_data.json`.
4. Conserva il tuo `verification.md` già aggiornato. Questo pacchetto non lo sostituisce.

## Secondo passaggio: manda un solo prompt a Codex

Apri in Codex la cartella del progetto. Apri `B_codex_handoff/prompts/00_codex_handoff.md`, copia tutto il contenuto e incollalo in Codex.

Non serve incollare separatamente i tre prompt operativi: il primo prompt dice a Codex dove leggerli. Quelli numerati 01, 02 e 03 definiscono i ruoli dei tre agenti che il programma dovrà eseguire.

## Che cosa deve succedere

Codex dovrà leggere le istruzioni, costruire il programma, preparare i dati derivati e verificare il funzionamento del codice con esempi artificiali chiaramente dichiarati. L'originale resta intatto.

Per eseguire veramente gli agenti servirà un modello configurato. Se non è disponibile, Codex dovrà spiegare che cosa manca: nessuna tabella dimostrativa potrà essere presentata come risultato dell'AI sul dataset. La disponibilità di Codex per scrivere il codice non stabilisce l'accesso del programma a un servizio di inferenza.

Quando il modello è configurato e rispetta i vincoli di trattamento dei dati del corso, il prompt prevede un piccolo pilot sulla validazione e poi una valutazione automatica su un campione casuale di test, entro il budget configurato. Non dovrai etichettare manualmente quei casi per calcolare gli errori: il verificatore userà le etichette del dataset.

I valori iniziali del file di configurazione sono proposte tecniche, non risultati già osservati. Codex dovrà documentare le scelte prima di usare le risposte del test. Le prove creative opzionali sono disattivate: le sceglierai tu prima di farle eseguire.

## Che cosa rimane a te

Leggere la spiegazione del metodo e dei risultati, elaborare l'analisi e scrivere la riflessione personale. Il controllo automatico delle previsioni non dimostra da solo la correttezza di tutte le spiegazioni. Nessuna verifica automatica va descritta come un tuo controllo manuale.

Nel brief compare un'indicazione condizionata ai progetti che etichettano testo: 200 elementi etichettati personalmente. La sua applicabilità al nuovo progetto non è stata stabilita. Il pacchetto non afferma che la verifica automatica sostituisca eventuali requisiti specifici concordati con il professore.

## Dove leggere i dettagli

- `architecture_B.md`: diagramma, input, attività e output.
- `prompts/00_codex_handoff.md`: prompt da incollare.
- `prompts/01_similarity_agent.md`: istruzioni di A1.
- `prompts/02_review_evidence_agent.md`: istruzioni di A2.
- `prompts/03_fit_decision_agent.md`: istruzioni di A3.
- `config/project_B.json`: parametri iniziali e modello da configurare.
- `verification_plan_A3.md`: controlli automatici principali e limiti.
- `templates/analysis_outline.md` e `templates/verification_record.md`: strutture da compilare con risultati reali.
- `templates/reflection_guide.md`: domande per la tua riflessione, senza risposte inventate.
