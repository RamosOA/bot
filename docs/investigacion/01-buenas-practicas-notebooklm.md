Para construir y mantener un bot de apuestas cuantitativo rentable a largo plazo en fútbol y baloncesto, las investigaciones destacan **10 prácticas fundamentales** que abarcan el modelado estadístico, la microestructura de mercado, la gestión de riesgo y la ejecución:

---

### **1. Selección del modelo adecuado según la naturaleza del deporte**
* **Fútbol (distribuciones discretas de goles):** El estándar cuantitativo es el **modelo de Dixon-Coles** (o variantes Poisson bivariadas/PARX). Modifica las distribuciones Poisson independientes incorporando un parámetro de corrección \\(\tau_\rho(x,y)\\) para ajustar la sobre-representación estructural de marcadores bajos (0-0, 1-0, 0-1, 1-1) y aplica un factor de **ponderación exponencial temporal** (\\(\phi(t) = e^{-\xi t}\\)) para dar más peso al rendimiento reciente.
* **Baloncesto (volumen continuo y ritmo elevado):** Al ser partidos de alta anotación (190–240+ puntos), se utilizan **distribuciones continuas Gaussianas o Student-\\(t\\)**. El modelo debe aislar la **eficiencia por posesión** (ratings ofensivos/defensivos \\(ORtg/DRtg\\) por cada 100 posesiones) del **ritmo de juego (*pace*)** para proyectar con precisión los hándicaps y totales.

---

### **2. Extracción precisa del margen de la casa (*De-vigging*) mediante Shin o Power**
* Evita la normalización multiplicativa simple (dividir entre el total del libro), ya que asume que el margen se distribuye proporcionalmente e ignora el **sesgo favorito-longshot (*favorite-longshot bias*)**.
* Utiliza el **método de Shin**, que modela matemáticamente el margen necesario para proteger al bookmaker contra apostadores informados (*insiders*), o el **método Power**, que aplica un exponente \\(k\\) para penalizar más a los *underdogs*. Ambos métodos aíslan de manera mucho más exacta las probabilidades reales del mercado (*fair odds*).

---

### **3. Evaluación de calidad con Log-Loss / Ignorance Score (no RPS)**
* Aunque el *Ranked Probability Score* (RPS) se usaba históricamente por penalizar según la "distancia" en resultados ordenados, los estudios demuestran que es ineficiente, no local y requiere muestras de datos excesivamente grandes.
* Evalúa la precisión probabilística mediante la **Log-Loss (Ignorance Score)** o el **Brier Score multiclase**. Log-Loss es una regla de puntuación estrictamente propia y local que identifica los mejores modelos de pronóstico de forma más rápida y fiable con muestras pequeñas de partidos.

---

### **4. Calibración probabilística obligatoria (Platt Scaling o Temperature Scaling)**
* Los modelos probabilísticos complejos y los algoritmos de aprendizaje automático tienden a producir **probabilidades mal calibradas** (comprimidas hacia la media). Si el bot asigna un 60% de probabilidad pero en la realidad ocurre un 70%, el dimensionamiento de las apuestas se distorsiona por completo.
* Aplica **Platt Scaling** (transformación sigmoide parametrizada) o **Temperature Scaling** mediante validación cruzada. Esto ajusta las probabilidades brutas para que la frecuencia observada coincida exactamente con la predicción.

---

### **5. Medición del valor real a través del CLV (*Closing Line Value*)**
* Los resultados a corto plazo sufren de alta varianza. Para validar si el bot tiene una ventaja matemática (*edge*) sostenible, mide su rendimiento contra la **línea de cierre sin margen (no-vig CLV)** de casas eficientes o exchanges (como Betfair o Pinnacle).
* Si el bot obtiene de forma consistente un valor esperado positivo (+EV) respecto a las cuotas de cierre en el momento del pitido inicial, garantizará rentabilidad a largo plazo.

---

### **6. Dimensionamiento del capital mediante Kelly Fraccional (*Quarter-Kelly*)**
* Utiliza el **Criterio de Kelly** para determinar el tamaño óptimo de la apuesta y maximizar el crecimiento logarítmico del capital.
* **No utilices Kelly completo (\\(c=1.0\\)):** Asume que el modelo conoce la probabilidad verdadera sin error; bajo incertidumbre de parámetros, provoca alta volatilidad y riesgo inminente de ruina (*la maldición de Kelly*).
* Aplica un **Kelly Fraccional (ej. Quarter-Kelly, \\(c=0.25\\))** limitado a un máximo de **2% de la banca por apuesta**. Esto captura alrededor del 75% del crecimiento teórico reduciendo la volatilidad y la racha de pérdidas (*drawdown*) a la mitad.

---

### **7. Tratamiento adecuado de combinadas y correlaciones (Cópulas y SGPs)**
* **Nunca multipliques probabilidades independientes** en combinadas de un mismo partido (*Bet Builders* o *Same Game Parlays*), ya que los eventos dentro de un juego están fuertemente correlacionados.
* Utiliza **Cópulas Gaussianas** o modelos de conjuntos de datos (*Ising AMM*) para calcular la probabilidad conjunta real \\(P(A \cap B) = P(A) \cdot P(B|A)\\). Esto permite explotar ineficiencias de precios cuando la casa aplica descuentos de correlación incorrectos. No obstante, la estrategia principal debe priorizar apuestas simples de volumen alto.

---

### **8. Integración dinámica de lesiones, rotaciones y alineaciones**
* Las bajas de última hora rompen la estacionariedad de los modelos estadísticos tradicionales.
* Configura un pipeline de actualización dinámica que tome datos de estado de jugadores e integre sus métricas de impacto individual (tales como *On/Off Net Ratings*, *xGI* o *WAR*).
* Re-calcula dinámicamente las expectativas de anotación (\\(ORtg/DRtg\\) o \\(\lambda_H, \lambda_A\\)) ajustadas al tiempo en pista proyectado. **Regla de oro:** Bloquea las ejecuciones automáticas 60 minutos antes del partido hasta que se publiquen las alineaciones oficiales.

---

### **9. Arquitectura de ejecución orientada a eventos (*Event-Driven*) con controles de riesgo**
* Evita el sondeo continuo mediante peticiones REST tradicionales; utiliza conexiones **WebSocket de transmisión en directo** (librerías como `betfairlightweight` y `flumine`) para capturar discrepancias de cuota antes de que el mercado se ajuste y evitar límites de API.
* Implementa cortafuegos de seguridad automatizados en el código de ejecución: **techo máximo por apuesta**, **límite de pérdida diaria acumulada**, **reconciliación de estados de orden** (para no duplicar entradas por reintentos de red) y **cancelación automática de órdenes al inicio (*In-Play Cutoff*)**.

---

### **10. Evitar los errores clásicos que arruinan un bot**
* **Overbetting / Apuestas de Kelly Completo:** Incurrir en un apalancamiento excesivo sin calibrar las probabilidades conduce a la bancarrota por varianza.
* **Sesgo de resultado (*Outcome Bias*):** Evaluar el bot por sus aciertos/pérdidas monetarias a corto plazo en lugar de medir la calidad probabilística (Log-Loss) y el CLV obtenido frente al mercado sin margen.
* **Tratar Bet Builders como independientes:** Asumir independencia entre selecciones del mismo partido conduce a estimaciones erróneas de valor (+EV).
* **Sobreajuste (*Overfitting*) sin decaimiento temporal:** No aplicar funciones de olvido exponencial a los partidos lejanos en el tiempo o entrenar modelos pesados en muestras pequeñas sin validación cruzada adecuada.

---

💡 Si deseas explorar en detalle cómo implementar en Python el algoritmo de **Shin** para eliminar el margen o ver el código de un modelo **Dixon-Coles**, dime y podemos estructurar el script para tu entorno.