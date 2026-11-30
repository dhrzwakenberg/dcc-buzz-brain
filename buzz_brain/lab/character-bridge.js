import { BUZZ_EVENTS } from '/character/src/buzz.js';

const moods = Object.freeze({
  neutral: ['friendly'], friendly: ['friendly'], curious: ['hint', 'focused'],
  thinking: ['thinking'], confused: ['confused'], excited: ['excited'],
  proud: ['proud'], concerned: ['concerned'], surprised: ['excited'],
  amused: ['friendly', 'hint'], sympathetic: ['concerned', 'friendly'], shy: ['friendly'],
});
const faceOptions = {
  surprised: { left: { shape: 'shock' }, right: { shape: 'shock' } },
  amused: { left: { shape: 'laugh' }, right: { shape: 'laugh' } },
  shy: { accent: 'blush' },
};
const gestures = Object.freeze({ tilt: 'think', nod: 'hover', blink: 'blink' });

export function characterDecision(reply, variation = 0, quiet = false) {
  const options = Object.hasOwn(moods, reply.emotion) ? moods[reply.emotion] : moods.neutral;
  const expressive = !quiet && reply.intensity >= 0.5;
  return {
    mood: quiet ? 'friendly' : options[variation % options.length],
    face: expressive && Object.hasOwn(faceOptions, reply.emotion) ? faceOptions[reply.emotion] : null,
    animation: expressive && Object.hasOwn(gestures, reply.gesture) ? gestures[reply.gesture] : null,
    attention: !quiet && ['code_editor', 'console', 'lesson'].includes(reply.attention) ? reply.attention : null,
    typing: !quiet,
  };
}

export class CharacterBridge {
  constructor(buzz, { stage, avoid, targets, log }) {
    this.buzz = buzz;
    this.avoid = avoid;
    this.targets = targets;
    this.log = log;
    this.visible = true;
    this.quiet = false;
    this.turn = 0;
    this.current = null;
    buzz.configure({ boundary: stage, followCursor: true, audioEnabled: false });
  }

  setPreset(personality) {
    this.buzz.configure({ personality });
  }

  setVisible(visible) {
    this.visible = visible;
    if (!visible && this.current?.speaking) this.stop();
    this.updateAutonomy();
  }

  setQuiet(quiet) {
    this.quiet = quiet;
    this.buzz.setFace(null);
    this.buzz.lookAt(null);
    this.buzz.setState(quiet ? 'quiet' : this.current && !this.current.speaking ? 'thinking' : 'idle');
    this.updateAutonomy();
  }

  updateAutonomy() {
    // The character already suspends idle scenes while thinking or speaking.
    this.buzz.pauseAutonomy(this.quiet || !this.visible || document.hidden);
  }

  begin(id) {
    this.stop();
    const ticket = { id, motion: new AbortController(), speaking: false, onEnd: null };
    this.current = ticket;
    if (!this.quiet && this.visible && !document.hidden) {
      this.buzz.wakeUp();
      this.buzz.setState('thinking');
      void this.buzz.playAnimation('think', { signal: ticket.motion.signal });
    }
    return ticket;
  }

  speak(ticket, result) {
    const buzz = this.buzz;
    if (ticket !== this.current) return { skipped: 'stale' };
    if (!this.visible || document.hidden) {
      this.stop();
      return { skipped: 'hidden' };
    }
    buzz.cancelAnimations();
    const decision = characterDecision(result.reply, this.turn++, this.quiet);
    if (!this.quiet) {
      buzz.setState(result.coaching ? 'guiding' : 'idle');
      buzz.setMood(decision.mood);
      buzz.setFace(decision.face);
      const target = this.targets[decision.attention];
      if (target?.getClientRects().length) buzz.lookAt(target);
      else decision.attention = null;
      if (decision.animation) {
        void buzz.playAnimation(decision.animation, { signal: ticket.motion.signal });
      }
    }
    ticket.speaking = true;
    ticket.onEnd = () => {
      if (this.current === ticket) this.stop();
    };
    buzz.addEventListener(BUZZ_EVENTS.speechEnd, ticket.onEnd, { once: true });
    const spoken = buzz.speak(result.reply.message, {
      duration: 6100, typing: decision.typing, avoid: this.avoid, signal: ticket.motion.signal,
    });
    if (!spoken) {
      this.stop();
      decision.skipped = 'speech_unavailable';
    }
    this.log('Character Bridge', spoken ? `${decision.mood} · ${decision.animation || 'geen gebaar'}` : 'Spraak niet beschikbaar');
    return decision;
  }

  stop() {
    const ticket = this.current;
    if (ticket) {
      this.current = null;
      if (ticket.onEnd) this.buzz.removeEventListener(BUZZ_EVENTS.speechEnd, ticket.onEnd);
      ticket.motion.abort();
      if (ticket.speaking) this.buzz.dismissSpeech();
      this.buzz.setFace(null);
      this.buzz.lookAt(null);
      if (!this.quiet) this.buzz.setState('idle');
    }
    this.updateAutonomy();
  }

  celebrateVerified(checkpoint) {
    // Called by a trusted host event. A model result never reaches this method.
    if (!checkpoint?.confirmed || this.quiet || this.current || !this.visible || document.hidden) return false;
    void this.buzz.celebrate();
    return true;
  }
}

export { BUZZ_EVENTS };
