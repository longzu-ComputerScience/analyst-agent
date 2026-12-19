import jenkins.model.Jenkins
import hudson.security.HudsonPrivateSecurityRealm
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.plugins.git.GitSCM
import hudson.plugins.git.UserRemoteConfig
import hudson.plugins.git.BranchSpec
import hudson.triggers.SCMTrigger
import org.jenkinsci.plugins.workflow.job.WorkflowJob
import org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition

def j = Jenkins.get()
def secretFile = new File('/run/jenkins/admin-password')
if (!secretFile.isFile()) {
    throw new IllegalStateException('Missing local admin password file in /run/jenkins')
}
if (!(j.securityRealm instanceof HudsonPrivateSecurityRealm)) {
    def realm = new HudsonPrivateSecurityRealm(false)
    realm.createAccount('admin', secretFile.text.trim())
    j.setSecurityRealm(realm)
    def authorization = new FullControlOnceLoggedInAuthorizationStrategy()
    authorization.setAllowAnonymousRead(false)
    j.setAuthorizationStrategy(authorization)
}
j.setNumExecutors(1)
j.setSlaveAgentPort(-1)
j.save()

def jobName = 'nhom24-pr15-ci'
def job = j.getItem(jobName)
if (job == null) {
    job = j.createProject(WorkflowJob, jobName)
    def scm = new GitSCM(
        [new UserRemoteConfig('file:///source', null, null, null)],
        [new BranchSpec('*/chore/ci-qa-pr14')],
        false, [], null, null, []
    )
    def flow = new CpsScmFlowDefinition(scm, 'Jenkinsfile')
    flow.setLightweight(false)
    job.setDefinition(flow)
    job.addTrigger(new SCMTrigger('H/5 * * * *'))
    job.save()
}
// The local demo controller reruns its pinned PR-15 pipeline after startup.
// Source remains checked out from a trusted, read-only local repository mount.
job.scheduleBuild2(0)
