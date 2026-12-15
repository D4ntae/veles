---
title: Veles documentation
description: Learn how to configure, extend, integrate, and deploy Veles.
sidebar:
  hidden: true
---

<div class="docs-home">
<p class="docs-lede">Veles is a configuration-driven build system for composing Windows loader artifacts from validated plugins, providers, and transforms. These guides cover the CLI workflow, configuration model, plugin API, and service integrations.</p>
<div class="docs-start">
<div>
<h2>Start with a build plan</h2>
<p>Install the toolchain, copy the example profile, and inspect the resolved plan before compiling anything.</p>
<p class="docs-start-links"><a href="/start-here/first-build/">Build your first artifact</a><a href="/start-here/installation/">Installation requirements</a></p>
</div>
<pre><code>cp build.example.toml build.toml
python veles.py doctor --config build.toml
python veles.py plan --config build.toml</code></pre>
</div>
<section class="docs-paths" aria-labelledby="paths-heading">
<h2 id="paths-heading">Find the right guide</h2>
<div class="docs-path-list">
<a href="/configuration/">
<strong>Configure a build</strong>
<span>Core settings, plugin selection, pipelines, compatibility, and validation.</span>
<em>Open guide</em>
</a>
<a href="/plugins/">
<strong>Understand the plugin system</strong>
<span>Delivery, processors, injection, runtime features, and output packaging.</span>
<em>Open guide</em>
</a>
<a href="/creating-plugins/">
<strong>Create a plugin</strong>
<span>Manifests, configuration schemas, build plans, and runtime hooks.</span>
<em>Open guide</em>
</a>
<a href="/integrations/">
<strong>Deploy or integrate Veles</strong>
<span>The authenticated build service, API workflow, and bundled C2 adapters.</span>
<em>Open guide</em>
</a>
</div>
</section>
<section class="docs-build-model" aria-labelledby="build-model-heading">
<div>
<h2 id="build-model-heading">How a build fits together</h2>
<p>A profile selects one implementation for each core stage, plus optional pipeline and runtime packages. Veles combines their schemas, validates compatibility, and produces an immutable build plan.</p>
<a href="/start-here/">Read the architecture overview</a>
</div>
<div class="docs-flow" aria-label="Veles build flow">
<div><code>build.toml</code><span>validated configuration</span></div>
<div><code>resolved plan</code><span>core + selected plugins</span></div>
<div><code>dist/</code><span>published artifacts</span></div>
</div>
</section>
<section class="docs-reference" aria-labelledby="reference-heading">
<h2 id="reference-heading">Reference</h2>
<nav aria-label="Documentation reference links">
<a href="/cli/">CLI commands</a>
<a href="/configuration/build-toml/">build.toml fields</a>
<a href="/creating-plugins/plugin-api/">Plugin API</a>
<a href="/integrations/authentication-api/">Service API workflow</a>
<a href="/reference/glossary/">Glossary</a>
<a href="/reference/troubleshooting/">Troubleshooting</a>
</nav>
</section>
</div>
