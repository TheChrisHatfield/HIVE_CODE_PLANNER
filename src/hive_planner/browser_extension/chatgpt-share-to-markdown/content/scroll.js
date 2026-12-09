(function () {
  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function findScrollContainer() {
    const turn = document.querySelector('[data-testid^="conversation-turn-"]');
    if (!turn) {
      return (
        document.scrollingElement ||
        document.documentElement ||
        document.body
      );
    }

    let el = turn.parentElement;
    while (el && el !== document.body) {
      const style = getComputedStyle(el);
      const overflowY = style.overflowY;
      if (
        (overflowY === "auto" || overflowY === "scroll") &&
        el.scrollHeight > el.clientHeight + 8
      ) {
        return el;
      }
      el = el.parentElement;
    }

    const main = document.querySelector("main");
    return main || document.scrollingElement || document.documentElement;
  }

  /**
   * Scroll upward so lazily loaded older turns are present in the DOM.
   */
  async function scrollConversationToTop(options) {
    const maxIterations = options?.maxIterations ?? 300;
    const delayMs = options?.delayMs ?? 120;
    const container = findScrollContainer();

    let prevTurnCount = -1;
    let prevHeight = -1;
    let stablePasses = 0;

    for (let i = 0; i < maxIterations; i++) {
      container.scrollTop = 0;
      if (container !== document.scrollingElement) {
        window.scrollTo(0, 0);
      }
      await sleep(delayMs);

      const turnCount = document.querySelectorAll(
        '[data-testid^="conversation-turn-"]'
      ).length;
      const height = container.scrollHeight;

      const stable =
        turnCount === prevTurnCount &&
        height === prevHeight &&
        container.scrollTop <= 1;

      if (stable) {
        stablePasses += 1;
        if (stablePasses >= 3) {
          return { ok: true, turnCount };
        }
      } else {
        stablePasses = 0;
      }

      prevTurnCount = turnCount;
      prevHeight = height;
    }

    return {
      ok: false,
      turnCount: document.querySelectorAll('[data-testid^="conversation-turn-"]')
        .length,
      message:
        "Could not confirm the full conversation loaded after scrolling.",
    };
  }

  globalThis.ChatGPTScroll = {
    scrollConversationToTop,
    findScrollContainer,
  };
})();
