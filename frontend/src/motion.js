/**
 * Configurações de animação compartilhadas.
 *
 * Define as "molas" e a transição de página usadas com a biblioteca Motion
 * e instala o efeito de "apertar" botões em toda a aplicação.
 */

/** Mola rápida: hover, item ativo da sidebar e pequenos deslocamentos. */
export const snappySpring = { type: 'spring', stiffness: 420, damping: 30, mass: 0.8 }

/** Mola suave: largura da sidebar, gaveta e entrada da ação da navbar. */
export const softSpring = { type: 'spring', stiffness: 260, damping: 30 }

/**
 * Troca de página: entra subindo com leve desfoque e sai para cima.
 * `transitionEnd: filter none` evita que um filtro residual quebre elementos `position: fixed`.
 */
export const pageTransition = {
  initial: { opacity: 0, y: 12, filter: 'blur(4px)' },
  animate: {
    opacity: 1,
    y: 0,
    filter: 'blur(0px)',
    transition: { duration: 0.32, ease: [0.22, 1, 0.36, 1] },
    transitionEnd: { filter: 'none' },
  },
  exit: { opacity: 0, y: -8, filter: 'blur(4px)', transition: { duration: 0.16, ease: 'easeIn' } },
}

/**
 * Indica se o usuário pediu ao sistema operacional para reduzir animações.
 * @returns {boolean}
 */
export const prefersReducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

// Elementos que recebem o efeito de "apertar" e a curva de aceleração usada nele.
const PRESSABLE_SELECTOR = '.btn, .icon-btn, .navbar-btn, .input-action, .period-option, .chip'
const PRESS_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)'

/**
 * Faz botões encolherem ao pressionar, em toda a aplicação, com um único conjunto de listeners.
 * Usar listeners no `document` (delegação de eventos) evita registrar um listener
 * em cada botão e funciona também para botões criados depois.
 */
export function installPressFeedback() {
  // Elementos atualmente pressionados, para que sejam soltos corretamente depois.
  const pressedElements = new Set()

  // Anima a escala do elemento, exceto se estiver desabilitado, se o usuário pediu
  // menos movimento ou se o navegador não suporta a Web Animations API.
  const animateScale = (element, scale, durationMs) => {
    if (element.disabled || prefersReducedMotion() || typeof element.animate !== 'function') return
    element.animate([{ transform: `scale(${scale})` }], { duration: durationMs, easing: PRESS_EASING, fill: 'forwards' })
  }
  // Encontra o botão "apertável" mais próximo do alvo do evento.
  const pressableFrom = (event) => event.target?.closest?.(PRESSABLE_SELECTOR) ?? null
  // Devolve o elemento ao tamanho normal, se ele estava pressionado.
  const release = (element) => {
    if (pressedElements.delete(element)) animateScale(element, 1, 260)
  }
  const releaseAll = () => pressedElements.forEach(release)

  // Ao pressionar: encolhe o botão rapidamente.
  document.addEventListener('pointerdown', (event) => {
    const element = pressableFrom(event)
    if (!element) return
    pressedElements.add(element)
    animateScale(element, 0.95, 90)
  }, { passive: true })
  // Ao soltar ou cancelar o toque: restaura todos os botões pressionados.
  document.addEventListener('pointerup', releaseAll, { passive: true })
  document.addEventListener('pointercancel', releaseAll, { passive: true })
  // Ao arrastar o ponteiro para fora do botão: restaura apenas esse botão.
  document.addEventListener('pointerout', (event) => {
    const element = pressableFrom(event)
    if (element && !element.contains(event.relatedTarget)) release(element)
  }, { passive: true })
}
