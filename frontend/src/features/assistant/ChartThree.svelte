<script>
  import MetricBars from '../fire-monitoring/components/MetricBars.svelte';
  import { onMount } from 'svelte';
  let { points, projectedFrom, unit, title, style = 'columns' } = $props();
  let host = $state();
  let failed = $state(false);
  let selected = $state(0);
  const fmt = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });

  onMount(() => {
    let disposed = false;
    let cleanup = () => {};
    Promise.all([import('three'), import('three/addons/controls/OrbitControls.js')]).then(([T, { OrbitControls }]) => {
      if (disposed) return;
      const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
      const scene = new T.Scene();
      const camera = new T.PerspectiveCamera(40, 1, .1, 120);
      const colors = getComputedStyle(host);
      const accent = colors.getPropertyValue('--accent').trim();
      const muted = colors.getPropertyValue('--muted').trim();
      const geometry = new T.BoxGeometry(1, 1, 1);
      const material = new T.MeshStandardMaterial({ color: accent });
      const projected = new T.MeshStandardMaterial({ color: muted });
      const lineMaterial = new T.LineBasicMaterial({ color: accent });
      const ridge = new T.BufferGeometry();
      const count = points.length;
      const gap = 9 / Math.max(1, count);
      const minimum = Math.min(0, ...points.map(p => p.value));
      const maximum = Math.max(1, ...points.map(p => p.value));
      const y = value => (value - minimum) / (maximum - minimum) * 4;
      const zero = y(0);
      const positions = [];
      points.forEach((point, i) => {
        const x = -4.5 + gap * (i + .5), height = y(point.value);
        positions.push(new T.Vector3(x, height, 0));
        const mesh = new T.Mesh(geometry, projectedFrom != null && i >= projectedFrom ? projected : material);
        mesh.position.set(x, style === 'ridge' ? height : (height + zero) / 2, 0);
        mesh.scale.set(gap * .78, style === 'ridge' ? .06 : Math.max(.012, Math.abs(height - zero)), style === 'ridge' ? .12 : .8);
        mesh.userData.index = i;
        scene.add(mesh);
      });
      ridge.setFromPoints(positions);
      if (style === 'ridge') scene.add(new T.Line(ridge, lineMaterial));
      const grid = new T.GridHelper(10, 10, muted, muted);
      grid.position.y = zero - .02;
      grid.material.transparent = true;
      grid.material.opacity = .27;
      scene.add(grid, new T.HemisphereLight(0xffffff, 0x354638, 2));
      const light = new T.DirectionalLight(0xffffff, 2);
      light.position.set(4, 8, 6);
      scene.add(light);
      camera.position.set(8, 6, 12);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.target.set(0, 1.6, 0);
      controls.enablePan = false;
      controls.enableZoom = false;
      controls.update();
      const render = () => renderer.render(scene, camera);
      controls.addEventListener('change', render);
      host.append(renderer.domElement);
      const ray = new T.Raycaster();
      const pointer = new T.Vector2();
      function inspect(event) {
        const rect = renderer.domElement.getBoundingClientRect();
        pointer.set((event.clientX - rect.left) / rect.width * 2 - 1, 1 - (event.clientY - rect.top) / rect.height * 2);
        ray.setFromCamera(pointer, camera);
        const hit = ray.intersectObjects(scene.children).find(hit => hit.object.userData.index != null);
        if (hit) selected = hit.object.userData.index;
      }
      renderer.domElement.addEventListener('pointermove', inspect);
      const observer = new ResizeObserver(() => {
        const width = host.clientWidth;
        if (!width) return;
        renderer.setSize(width, 280);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        camera.aspect = width / 280;
        camera.updateProjectionMatrix();
        render();
      });
      observer.observe(host);
      cleanup = () => {
        observer.disconnect();
        renderer.domElement.removeEventListener('pointermove', inspect);
        controls.dispose();
        renderer.dispose();
        renderer.domElement.remove();
        geometry.dispose();
        material.dispose();
        projected.dispose();
        ridge.dispose();
        grid.dispose();
        lineMaterial.dispose();
      };
    }).catch(() => { if (!disposed) failed = true; });
    return () => { disposed = true; cleanup(); };
  });
</script>

{#if failed}
  <MetricBars data={points.map((point, id) => ({
    ...point, id, display: fmt.format(point.value) + (projectedFrom != null && id >= projectedFrom ? ' · estimado' : '')
  }))} />
{:else}
  <div class="scene" bind:this={host} role="img" aria-label={title + ', gráfico 3D'}></div>
  <div class="caption">
    <span>Arraste para girar</span>
    <span>{points[selected].label}</span>
    <strong>{fmt.format(points[selected].value)} {unit}{projectedFrom != null && selected >= projectedFrom ? ' · estimado' : ''}</strong>
  </div>
{/if}

<style>
  .scene { min-height: 280px; overflow: hidden; }
  .scene :global(canvas) { display: block; max-width: 100%; }
  .caption { display: flex; gap: 8px 14px; flex-wrap: wrap; align-items: center; color: var(--muted); font-size: .8rem; }
</style>
