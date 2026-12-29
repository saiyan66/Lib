import { memo, useRef, useState, type FormEvent, type PointerEvent } from 'react';
import { useBoard, type BoardProps, type Color, type Label, type Point, type Stroke } from './useBoard';
import './board.css';

const palette = { ink: '#37342e', olive: '#536943', clay: '#ad5534', blue: '#406783' };
const colors = Object.keys(palette) as Color[];
const width = 900;
const height = 480;
const lineHeight = 34;

function boardPoint(event: PointerEvent<SVGSVGElement>): Point {
  const rect = event.currentTarget.getBoundingClientRect();
  const x = Math.round((event.clientX - rect.left) * width / rect.width);
  const y = Math.round((event.clientY - rect.top) * height / rect.height);
  return [Math.max(0, Math.min(width, x)), Math.max(0, Math.min(height, y))];
}

function Drawing({ points, color }: Stroke) {
  if (points.length === 1) return <circle cx={points[0][0]} cy={points[0][1]} r={2} fill={palette[color]} />;
  return <polyline points={points.join(' ')} fill="none" stroke={palette[color]} strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />;
}

function BoardText({ text, color, position }: Label) {
  const lines: string[] = [];
  let line = '';
  for (const word of text.split(/\s+/)) {
    if (line && line.length + word.length >= 28) {
      lines.push(line);
      line = '';
    }
    line += (line ? ' ' : '') + word;
    while (Array.from(line).length > 28) {
      const characters = Array.from(line);
      lines.push(characters.slice(0, 28).join(''));
      line = characters.slice(28).join('');
    }
  }
  lines.push(line);
  const longest = Math.max(...lines.map((part) => Array.from(part).length));
  const x = Math.min(position[0], width - longest * 17 - 8);
  const y = Math.min(position[1], height - lines.length * lineHeight - 4);
  return (
    <text fill={palette[color]} fontSize={27} fontFamily="ui-monospace, monospace">
      {lines.map((part, index) => <tspan key={index} x={x} y={y + 27 + lineHeight * index}>{part}</tspan>)}
    </text>
  );
}

const SavedMark = memo(function SavedMark({ content, author }: { content: Label | Stroke; author: string }) {
  return (
    <g>
      <title>{author}</title>
      {content.kind === 'stroke' ? <Drawing {...content} /> : <BoardText {...content} />}
    </g>
  );
});

export function RoomBoard(props: BoardProps) {
  const board = useBoard(props);
  const [color, setColor] = useState<Color>('ink');
  const [tool, setTool] = useState<'pen' | 'text'>('pen');
  const [text, setText] = useState('');
  const [position, setPosition] = useState<Point>([36, 36]);
  const [preview, setPreview] = useState<Stroke | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const drawing = useRef<{ pointer: number; stroke: Stroke } | null>(null);

  function start(event: PointerEvent<SVGSVGElement>) {
    if (!board.ready || drawing.current || event.button !== 0 || !event.isPrimary) return;
    const point = boardPoint(event);
    if (tool === 'text') {
      setPosition(point);
      input.current?.focus({ preventScroll: true });
      return;
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    const stroke: Stroke = { kind: 'stroke', color, points: [point] };
    drawing.current = { pointer: event.pointerId, stroke };
    setPreview(stroke);
  }

  function move(event: PointerEvent<SVGSVGElement>) {
    const active = drawing.current;
    if (!active || active.pointer !== event.pointerId) return;
    const point = boardPoint(event);
    const points = active.stroke.points;
    const last = points[points.length - 1];
    if (point[0] === last[0] && point[1] === last[1]) return;
    // Reduce the sampling density on long strokes to fit the per-mark limit.
    const sampled = points.length >= 1024 ? points.filter((_, index) => index % 2 === 0) : points;
    active.stroke = { ...active.stroke, points: [...sampled, point] };
    setPreview(active.stroke);
  }

  function finish(event: PointerEvent<SVGSVGElement>) {
    const active = drawing.current;
    if (active?.pointer !== event.pointerId) return;
    if (event.type === 'pointerup') {
      move(event);
      board.add(active.stroke);
    }
    drawing.current = null;
    setPreview(null);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!text.trim() || !board.ready) return;
    board.add({ kind: 'text', color, position, text: text.trim() });
    setText('');
    setPosition([position[0], (position[1] + lineHeight) % (height - lineHeight)]);
    input.current?.focus();
  }

  if (board.unavailable) return <p role="alert">This room’s board is unavailable.</p>;

  return (
    <section className="room-board" aria-labelledby="board-heading">
      <div className="board-header">
        <h2 id="board-heading">Board</h2>
        <div className="board-tools">
          <div className="board-modes">
            <button type="button" aria-pressed={tool === 'pen'} onClick={() => setTool('pen')}>Pen</button>
            <button type="button" aria-pressed={tool === 'text'} onClick={() => setTool('text')}>Text</button>
          </div>
          <div className="board-colors" role="group" aria-label="Board color">
            {colors.map((choice) => (
              <button
                key={choice} type="button" aria-label={choice} aria-pressed={color === choice}
                style={{ color: palette[choice] }} onClick={() => setColor(choice)}
              />
            ))}
          </div>
          <button type="button" className="board-undo" title="Undo your last mark" disabled={!board.canUndo} onClick={board.undo}>Undo</button>
        </div>
      </div>
      {tool === 'text' && (
        <form className="board-text" onSubmit={submit}>
          <input
            ref={input} autoFocus aria-label="Board text" placeholder="Type here, then tap the board to position"
            value={text} maxLength={120} onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => { if (event.key === 'Escape') setTool('pen'); }}
          />
          <button type="submit" disabled={!text.trim() || !board.ready}>Add text</button>
        </form>
      )}
      <div className="board-paper">
        <svg
          className={tool === 'text' ? 'board-place' : 'board-draw'}
          viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Shared drawing area"
          onPointerDown={start} onPointerMove={move} onPointerUp={finish}
          onPointerCancel={finish} onLostPointerCapture={finish}
        >
          {board.marks.map(({ id, content, author_name }) => content && <SavedMark key={id} content={content} author={author_name} />)}
          {preview && <Drawing {...preview} />}
          {tool === 'text' && (
            <g opacity={0.75}>
              {text.trim()
                ? <BoardText kind="text" text={text.trim()} color={color} position={position} />
                : <path d={`M${position[0]} ${position[1]}v26`} stroke={palette[color]} strokeWidth={2} />}
            </g>
          )}
        </svg>
        {!board.ready && !board.failed && <span className="board-hint">Loading board…</span>}
        {board.ready && !preview && board.marks.length === 0 && tool === 'pen' && (
          <span className="board-hint">Draw here or choose Text to add an idea</span>
        )}
      </div>
      {board.unsaved ? (
        <p role="alert">Some changes haven’t saved. <button type="button" onClick={board.retry}>Retry</button></p>
      ) : board.failed ? (
        <p role="alert">Board updates paused. <button type="button" onClick={board.refresh}>Reconnect</button></p>
      ) : board.saving && <span className="board-saving" role="status">Saving…</span>}
    </section>
  );
}
