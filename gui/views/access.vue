<script>
import { b64DecodeUnicode } from "@/utils/utils";
import { toast as bulmaToast } from "bulma-toast";
import { useDialog } from "@/utils/dialog";
    export default {
      inject: ["$api"],
      data() {
        return {
          // Core variables
          agents: [],
          links: [],
          obfuscators: [
                {
                    "description": "Obfuscates commands in base64",
                    "name": "base64"
                },
                {
                    "description": "Obfuscates commands in base64, then adds characters to evade base64 detection. Disclaimer: this may cause duplicate links to run.",
                    "name": "base64jumble"
                },
                {
                    "description": "Obfuscates commands in base64, then removes padding",
                    "name": "base64noPadding"
                },
                {
                    "description": "Obfuscates commands through a caesar cipher algorithm, which uses a randomly selected shift value.",
                    "name": "caesar cipher"
                },
                {
                    "description": "Does no obfuscation to any command, instead running it in plain text",
                    "name": "plain-text"
                },
                {
                    "description": "Obfuscates commands through image-based steganography",
                    "name": "steganography"
                }
            ],
          selectedObfuscator: 'base64',
          selectedAgent: {},
          selectedAgentPaw: '',
          abilities: [],
          filteredAbilities: [],
          selectedAbility: {},
          selectedAbilityId: '',
          tactics: [],
          selectedTactic: '',
          techniques: [],
          selectedTechnique: '',
          searchQuery: '',
          searchResults: [],
          // Modals
          showOutputModal: false,
          outputLinkId: '',
          outputCommand: '',
          outputResult: '',
          showRunModal: false,
          isExecuting: false,
          isIncomplete: false,
          hasSaidThatItFailed: false,
          facts: []
        };
      },
      created() {
        const page = this;
        useDialog({ get value() { return page.$refs.outputWindow; } }, () => this.showOutputModal, () => { this.showOutputModal = false; });
        useDialog({ get value() { return page.$refs.runWindow; } }, () => this.showRunModal, () => { this.showRunModal = false; });
        this.initPage();
      },
      methods: {
        async initPage() {
          await this.readLists();
          while (this.$refs.headerAccess) {
            await this.sleep(3000);
            if (!this.$refs.headerAccess) return; // somebody has left the page
            // After a failure at the start, the page asks for everything again
            if (this.isIncomplete) await this.readLists();
            else await this.refreshAgents(); // one question after the other: an older answer could lack the agent that somebody has chosen since
          }
        },

        async readLists() {
          this.isIncomplete = true;
          try {
            const agentsRes = await this.$api.get('/api/v2/agents');
            this.agents = agentsRes.data;
            const abilityRes = await this.$api.get('/api/v2/abilities');
            this.abilities = abilityRes.data;
            const obfuscatorsRes = await this.$api.get('/api/v2/obfuscators');
            this.obfuscators = obfuscatorsRes.data;
            this.isIncomplete = false;
            this.hasSaidThatItFailed = false;
          } catch (error) {
            this.sayOnce('There was an error initializing the page');
            console.error(error);
          }
        },

        // The page asks every three seconds. While no answer comes, one message is enough
        sayOnce(message) {
          if (!this.hasSaidThatItFailed) this.toast(message, false);
          this.hasSaidThatItFailed = true;
        },

        selectAgent() {
          this.selectedAgent = this.agents.find((agent) => agent.paw === this.selectedAgentPaw) || {};
          this.links = this.selectedAgent.links || [];
          if (!this.selectedAgent.paw) {
            this.toast(`The agent ${this.selectedAgentPaw} is no longer there`, false);
            this.selectedAgentPaw = '';
          }
          this.filterAbilitiesByPlatform();
        },

        filterAbilitiesByPlatform() {
          let platform = this.selectedAgent.platform;
          this.filteredAbilities = [];
          this.abilities.forEach((ability) => {
            let execPlatforms = ability.executors.map((exec) => exec.platform);
            if (execPlatforms.includes(platform)) {
              this.filteredAbilities.push(ability);
            }
          });
        },

        async refreshAgents() {
          try {
            const res = await this.$api.get('/api/v2/agents');
            this.agents = res.data;
            this.hasSaidThatItFailed = false;
            if (this.selectedAgentPaw) {
              this.selectAgent();
            }
          } catch (error) {
            this.sayOnce('There was an error refreshing the page');
            console.error(error);
          }
        },

        getLinkStatus(link) {
          if (link.status === 0) {
            return 'success';
          } else if (link.status > 0) {
            return 'failed';
          } else {
            return 'in progress';
          }
        },

        showOutput(link) {
          this.outputLinkId = link.id;
          this.$api.get(`/api/v2/agents/${encodeURIComponent(link.paw)}/links/${encodeURIComponent(link.id)}/result`).then((data) => {
            if (link.id !== this.outputLinkId) return; // a late answer: somebody has asked for another output since
            this.outputCommand = b64DecodeUnicode(link.command);
            try {
              this.outputResult = JSON.parse(b64DecodeUnicode(data.data.result));
            } catch (SyntaxError) {
              this.outputResult = ""
            }
            this.showOutputModal = true;
          }).catch((error) => {
            this.toast('There was an error reading the output', false);
            console.error(error);
          });
        },

        searchForAbility() {
          this.searchResults = [];
          if (!this.searchQuery) return;
          this.filteredAbilities.forEach((ability) => {
            if (ability.name.toLowerCase().indexOf(this.searchQuery.toLowerCase()) > -1) {
              this.searchResults.push({
                ability_id: ability.ability_id,
                name: ability.name
              });
            }
          });
        },

        selectAbility(id) {
          this.searchQuery = '';
          this.searchResults = [];
          this.selectedAbility = this.abilities.find((ability) => ability.ability_id === id);
          this.selectedTactic = this.selectedAbility.tactic;
          this.selectedTechnique = this.selectedAbility.technique_id;
          this.selectedAbilityId = id;
          this.findFacts();
        },

        findFacts() {
          let rxp = /#{([^}]+)}/g;
          let match;
          let matches = [];
          let commands = this.selectedAbility.executors.map((exec) => exec.command);
          commands.forEach((command) => {
            while (match = rxp.exec(command)) {
              matches.push(match[1]);
            }
          });
          this.facts = [...new Set(matches)].map((fact) => { 
            return { trait: fact, value: '' };
          });
        },

        async execute() {
          if (this.isExecuting) return;
          if (this.facts.length && this.facts.filter((fact) => !fact.value).length) {
            this.toast('Fact values cannot be empty!', false);
            return;
          }

          let requestBody = {
            ability_id: this.selectedAbilityId,
            facts: this.facts,
            obfuscator: this.selectedObfuscator
          };

          this.isExecuting = true;
          try {
            await this.$api.post(`/api/v2/agents/${encodeURIComponent(this.selectedAgentPaw)}/links`, requestBody);
            this.showRunModal = false;
            this.refreshAgents();
            this.toast('Executed ability', true);
          } catch (error) {
            this.toast(error.response?.data?.error || 'There was an error executing the ability', false);
            console.error(error);
          } finally {
            this.isExecuting = false;
          }
        },

        sleep(ms) {
          return new Promise(resolve => setTimeout(resolve, ms));
        },

        toast(message, success) {
          bulmaToast({
            message: document.createTextNode(message), type: success ? 'is-success' : 'is-danger',
            position: 'bottom-right', dismissible: true, pauseOnHover: true, duration: 3000
          });
        }
      }
    };
</script>

<template lang="pug">
.content(ref="headerAccess")
    h2 Access
    p Here you can task any agent with any ability from the database - outside the scope of an operation. This is especially useful for conducting initial access attacks. To do this, deploy an agent locally and task it with either pre-ATT&CK or initial access tactics, pointed at any target. You can even deploy an agent remotely and use it as a proxy to conduct your initial access attacks. To the right, you'll see every ability directly tasked to an agent.
    hr
// AGENT SELECTION

div.mb-6
    form(@submit.prevent)
        #select-agent.field.has-addons
            label.label.mr-5 Select an agent
            .control.is-expanded
                .select.is-small.is-fullwidth
                    select(v-on:change="selectAgent()" v-model="selectedAgentPaw")
                        option(value="" disabled selected) Select an agent
                        template(v-for="agent of agents" :key="agent.paw")
                            option(v-bind:value="agent.paw" v-text="`${agent.host} - ${agent.paw}`")

div.has-text-centered.content(v-show="!selectedAgentPaw")
    p Select an agent to get started

div.mb-3(v-show="selectedAgentPaw")
    .is-flex.is-flex-wrap-wrap.is-align-items-center(v-show="selectedAgentPaw")
        button.button.is-primary.is-small.mr-6(@click="showRunModal = true")
            span.icon
                font-awesome-icon(icon="fas fa-running")
            span Run an Ability
        span.mr-6
            strong.mr-4 Agent Platform
            span(v-text="selectedAgent.platform")
        span
            strong.mr-4 Compatible Abilities
            span(v-text="filteredAbilities.length")
    p.has-text-centered.content(v-show="!links.length") No links to show

.table-container(v-show="selectedAgentPaw && links.length")
    table.table.is-striped.is-fullwidth
        thead
            tr
                th order
                th name
                th tactic
                th status
                th
        tbody
            tr.pointer(v-for="(link, index) in links", :key="link.unique")
                td(v-text="index + 1")
                td(v-text="link.ability.name")
                td(v-text="link.ability.tactic")
                td(v-text="getLinkStatus(link)" v-bind:class="{ 'has-text-danger': getLinkStatus(link) === 'failed', 'has-text-success': getLinkStatus(link) === 'success' }")
                td
                    button.button.is-small.is-primary(@click="showOutput(link)") Output

// MODALS

div.modal(v-bind:class="{ 'is-active': showOutputModal }")
    .modal-background(@click="showOutputModal = false")
    .modal-card.is-large(ref="outputWindow" role="dialog" aria-modal="true" aria-label="Link Output")
        header.modal-card-head
            p.modal-card-title Link Output
        section.modal-card-body
            label.label Command
            pre(v-text="outputCommand")
            label.label Standard Output
            pre(v-text="outputResult.stdout || '[ no output to show ]'")
            label.label Standard Error
            pre(v-text="outputResult.stderr || '[ no errors to show ]'")
        footer.modal-card-foot
            nav.level
                .level-left
                .level-right
                    .level-item
                        button.button.is-small(@click="showOutputModal = false") Close

div.modal(v-bind:class="{ 'is-active': showRunModal }")
    .modal-background(@click="showRunModal = false")
    .modal-card.is-medium(ref="runWindow" role="dialog" aria-modal="true" aria-label="Run an Ability")
        header.modal-card-head
            p.modal-card-title Run an Ability
        section.modal-card-body
            p.has-text-centered.mb-3 Select an Ability
            form.mb-3(@submit.prevent)
                .field.is-horizontal
                    .field-label.is-small
                        label.label
                            span.icon.is-small
                                font-awesome-icon(icon="fas fa-search")
                    .field-body
                        .field
                            .control
                                input.input.is-small(v-model="searchQuery" placeholder="Search for an ability..." v-on:keyup="searchForAbility()")
                                .search-results
                                    template(v-for="result in searchResults", :key="result.ability_id")
                                        p(role="button" tabindex="0" @click="selectAbility(result.ability_id)" @keydown.enter.prevent="selectAbility(result.ability_id)" @keydown.space.prevent="selectAbility(result.ability_id)" v-text="result.name")
            form(@submit.prevent)
                .field.is-horizontal
                    .field-label.is-small
                        label.label Tactic
                    .field-body
                        .field
                            .control
                                div.select.is-small.is-fullwidth
                                    select(v-model="selectedTactic" v-on:change="selectedAbilityId = ''")
                                        option(disabled selected value="") Choose a tactic 
                                        option(v-for="tactic of [...new Set(filteredAbilities.map((e) => e.tactic))]", :key="tactic" :value="tactic") {{ tactic }}
                .field.is-horizontal
                    .field-label.is-small
                        label.label Technique
                    .field-body
                        .field
                            .control
                                div.select.is-small.is-fullwidth
                                    select(v-model="selectedTechnique" v-bind:disabled="!selectedTactic" v-on:change="selectedAbilityId = ''")
                                        option(disabled selected value="") Choose a technique 
                                        template(:key="exploit.technique_id" v-for="exploit of [...new Set(filteredAbilities.filter((e) => selectedTactic === e.tactic).map((e) => e.technique_id))].map((t) => filteredAbilities.find((e) => e.technique_id === t))")
                                            option(v-bind:value="exploit.technique_id" v-text="`${exploit.technique_id} | ${exploit.technique_name}`")
                .field.is-horizontal
                    .field-label.is-small
                        label.label Ability
                    .field-body
                        .field
                            .control
                                div.select.is-small.is-fullwidth
                                    select(v-model="selectedAbilityId", v-bind:disabled="!selectedTechnique" v-on:change="selectAbility(selectedAbilityId)")
                                        option(disabled selected value="") Choose an ability 
                                        template(v-for="ability of filteredAbilities.filter((e) => selectedTactic === e.tactic && selectedTechnique === e.technique_id)", :key="ability.ability_id")
                                            option(v-bind:value="ability.ability_id" v-text="ability.name")
            template(v-if="selectedAbilityId")
                .content
                    hr
                    h3 {{ selectedAbility.name }}
                    p {{ selectedAbility.description }}

                    form.mb-4(@submit.prevent)
                        .field.is-horizontal
                            .field-label.is-small
                                label.label Obfuscator

                            .field-body
                                .field.is-narrow
                                    .control.is-expanded
                                        .select.is-fullwidth.is-small
                                            select(v-model="selectedObfuscator")
                                                template(v-for="obf in obfuscators" :key="obf.name")
                                                    option(v-bind:value="obf.name" v-text="obf.name")

                        template(v-for="fact in facts" :key="fact.trait")
                            .field.is-horizontal
                                .field-label.is-small
                                    label.label {{ fact.trait }}

                                .field-body
                                    .field
                                        .control
                                            input.input.is-small.is-fullwidth(v-model="fact.value" placeholder="Enter a value...")

                    button.button.is-small.is-primary.is-fullwidth(@click="execute()" :disabled="isExecuting") Execute

        footer.modal-card-foot
            nav.level
                .level-left
                .level-right
                    .level-item
                        button.button.is-small(@click="showRunModal = false") Close

</template>

<style scoped>
#select-agent {
    max-width: var(--size-read);
    margin: 0 auto;
}
#select-agent .label {
    flex: none;
}

.search-results {
    overflow-y: scroll;
    max-height: var(--size-list);
    background-color: #010101;
    border-radius: 0 4px;
}
.search-results p {
    margin-bottom: 0 !important;
    padding: 5px;
    cursor: pointer;
}
.search-results p:hover {
    background-color: #484848;
}

/* What somebody typed can be long, without a space. It breaks, so that the button of its row stays in sight. */
td {
    max-width: var(--size-col);
    overflow-wrap: break-word;
}
/* The name takes the room that the others leave */
td:nth-child(2) {
    max-width: none;
    overflow-wrap: anywhere;
}
/* The label can be the name of a fact, which needs more room than an ordinary word */
.field-label.is-small {
    flex-grow: 2;
    font-size: var(--size-letter-small);
}
.field .label,
.content :is(h3, p),
.search-results p {
    overflow-wrap: anywhere;
}
</style>
