`timescale 1ns/1ps
`default_nettype none
// Engineering checks only. One DUT reused after reset. No loaded weights, forced
// cells, direct memory writes, external choice or supplied full A-to-goal path.
// A behavioral difference is an observation, NOT a requirement to pass wiring.
module route_c_loop_tb;
 localparam [1:0] OBS=0, EXPLORE=1, DIRECT=2, TEST=3;
 localparam [15:0] A=16'h3333, B=16'h000f, D=16'h00f0,
                   C=16'h0f00, E=16'hf000, X=16'h333c, Y=16'hccc3;
 reg clk=0, rst=1, req=0, goal=0, mask=0, fb_valid=0, outcome=0;
 reg [1:0] op=0;
 reg [15:0] cue=0, successor=0;
 wire ready,fb_ready,done,fault,sealed,action_valid,action,resting,exploring,missing,weight_write;
 wire [95:0] tr0,tr1; wire signed [31:0] s0,s1; wire [15:0] phase;
 always #10 clk=!clk;
 route_c_loop #(.SEED(16'h1555)) dut(
   .clk(clk),.rst(rst),.req(req),.op(op),.cue(cue),.goal(goal),.reserve(5'd24),.mask_late(mask),
   .fb_valid(fb_valid),.successor(successor),.outcome(outcome),.ready(ready),.fb_ready(fb_ready),
   .done(done),.fault(fault),.sealed(sealed),.action_valid(action_valid),.action(action),
   .resting(resting),.exploring(exploring),.missing(missing),.weight_write(weight_write),
   .trace_a(tr0),.trace_b(tr1),.pred_a(s0),.pred_b(s1),.rng_view(phase));
 integer clock_no=0;
 always @(posedge clk)begin
  clock_no<=clock_no+1;
  if(!rst && sealed)begin
   if(fb_ready || dut.train_edge || dut.local_fire)$fatal(1,"write or feedback during test");
   if(dut.nn_start && !(dut.nn_op==8'hd1 || dut.nn_op==8'hd3))$fatal(1,"bad probe");
  end
 end
 reg [15:0] shared_w[0:255];reg [9:0] frozen_g[0:1023];reg [15:0] shared_rng;
 reg [95:0] traces0[0:3],traces1[0:3];reg signed [31:0] pleft[0:3],pright[0:3];
 reg [3:0] choices,validity,random_pick;integer elapsed[0:3];integer turn;
 integer visit0,visit1,updates,issued;
 reg [15:0] before_w[0:255];
 reg awaiting_action,chosen;
 // Independent observer only. Sum all six ordered pairs of time slots;
 // never use the DUT's forward/reverse wires, write strobe or confidence bit.
 function automatic integer coefficient(input [63:0] sequence_bits,input integer address,input reverse_order);
  integer src,dst,u,v,sum,pre_spike,post_spike;
  begin
   src=reverse_order ? address/16 : address%16;
   dst=reverse_order ? address%16 : address/16;
   sum=0;
   for(u=0;u<3;u=u+1)begin
    pre_spike=sequence_bits[16*u+src] ? 3 : -1;
    for(v=u+1;v<4;v=v+1)begin
     post_spike=sequence_bits[16*v+dst] ? 3 : -1;
     sum=sum+(4>>u)*pre_spike*post_spike;
    end
   end
   coefficient=sum;
  end
 endfunction
 function automatic integer signed_weight(input [15:0] bits);
  begin signed_weight=bits; if(bits[15])signed_weight=signed_weight-65536;end
 endfunction
 function automatic integer projected(input [63:0] pattern,input reverse_order);
  integer k,sum;
  begin
   sum=0;
   for(k=0;k<256;k=k+1)
    sum=sum+signed_weight(before_w[k])*coefficient(pattern,k,reverse_order);
   projected=sum;
  end
 endfunction
 task automatic check_feedback(input [63:0] pattern,input allow_learning,input y,input motor);
  integer k,prior_value,expected,sign_y,prior_score;
  begin
   if((^pattern)===1'bx || (^motor)===1'bx || (^allow_learning)===1'bx)$fatal(1,"unknown update input");
   sign_y=y ? 1 : -1;
   prior_score=projected(pattern,motor);
   if(dut.p0!==projected(pattern,0) || dut.p1!==projected(pattern,1))$fatal(1,"training projection mismatch");
   for(k=0;k<256;k=k+1)begin
    prior_value=signed_weight(before_w[k]);expected=prior_value;
    if(allow_learning && prior_score*sign_y<32768)
     expected=prior_value+sign_y*coefficient(pattern,k,motor);
    if(expected>32767)expected=32767;
    if(expected< -32767)expected=-32767;
    if(dut.nn.w[k]!==expected[15:0])$fatal(1,"weight[%0d] old=%0d expected=%0d actual=%h",k,prior_value,expected,dut.nn.w[k]);
   end
  end
 endtask
 task automatic start_trial;
  integer j;
  begin
   rst=1;req=0;fb_valid=0;successor=0;outcome=0;repeat(5)@(negedge clk);
   rst=0;while(!ready)begin @(negedge clk);if(fault)$fatal(1,"boot");end
   if(dut.bg.live!==0 || phase!==16'h1555)$fatal(1,"not a fresh trial");
   for(j=0;j<256;j=j+1)if(dut.nn.w[j]!==0)$fatal(1,"weight not cleared");
   visit0=0;visit1=0;updates=0;
  end
 endtask
 task automatic issue(input [1:0] cmd,input [15:0] pat,input want,input cut);
  begin
   while(!ready)begin @(negedge clk);if(fault)$fatal(1,"not ready");end
   issued=clock_no;op=cmd;cue=pat;goal=want;mask=cut;req=1;
   @(negedge clk);req=0;cue=0;goal=!want;mask=!cut;op=0;
  end
 endtask
 task automatic finish_ok;
  begin
   while(!done)begin @(negedge clk);if(fault)$fatal(1,"stuck or faulted at %d",clock_no);end
   if(fault || dut.nn.pending)$fatal(1,"pending transaction");
  end
 endtask
 task automatic submit(input [15:0] target,input y);
  begin
   if(!fb_ready)$fatal(1,"feedback before request");
   successor=target;outcome=y;fb_valid=1;@(negedge clk);fb_valid=0;successor=0;outcome=0;
   finish_ok();
  end
 endtask
 task automatic show_edge(input [15:0] src,input [15:0] target);
  begin
   issue(OBS,src,0,0);
   if(!fb_ready || action_valid)$fatal(1,"observation phase");submit(target,0);
  end
 endtask
 task automatic experience(input [1:0] cmd,input [15:0] pat,input want);
  integer k,changed;
  begin
   for(k=0;k<256;k=k+1)before_w[k]=dut.nn.w[k];
   issue(cmd,pat,want,0);
   while(!fb_ready && !done && !fault)@(negedge clk);
   if(fault || missing)$fatal(1,"missing directly learned successor");
   if(fb_ready)begin
    if(!action_valid || resting)$fatal(1,"outcome requested without movement");
    chosen=action;
    repeat(2)begin @(negedge clk);if(action!==chosen || !fb_ready || action_valid)$fatal(1,"action changed before feedback");end
    for(k=0;k<256;k=k+1)
     if(dut.nn.w[k]!==before_w[k])$fatal(1,"weight changed before feedback");
    if(cmd==EXPLORE)begin
     if(chosen)visit1=visit1+1;else visit0=visit0+1;
     submit(chosen ? D : B,0);
    end else begin
     // X and Y are calibration cues, never the held-out intermediates B,D.
     // Both possible motor actions receive the actual endpoint's binary property.
     submit(0,pat==X);
    end
   end else if(!resting)$fatal(1,"unexplained silent action");
   // Reconstruct the input from the observation, not from the eligibility circuit.
   check_feedback(cmd==DIRECT ? tr0[63:0] : {4{pat}},cmd==DIRECT && !resting,pat==X,action);
   changed=0;
   for(k=0;k<256;k=k+1)begin
    if((^dut.nn.w[k])===1'bx)$fatal(1,"unknown weight");
    if(dut.nn.w[k]!==before_w[k])changed=changed+1;
   end
   if((cmd==EXPLORE || resting) && (changed!=0 || weight_write!==0))$fatal(1,"unexpected update");
   if(weight_write!==(changed!=0))$fatal(1,"write indication disagrees with readback");
   if(changed!=0)updates=updates+1;
  end
 endtask
 // Identify each frontier by the actual recruited prototype, not a unit number.
 // Only the testbench sees these labels after the choice; nothing is fed back.
 function automatic [31:0] prototype_mask(input [15:0] pat);
  integer i;
  begin
   prototype_mask=0;
   for(i=0;i<32;i=i+1)if(i<dut.bg.live && dut.bg.proto[i]===pat)prototype_mask[i]=1'b1;
  end
 endfunction
 task automatic test_once(input integer idx);
  integer j;
  reg [4095:0] matrix_record;
  reg [63:0] path0,path1;
  begin
   for(j=0;j<256;j=j+1)begin
    before_w[j]=dut.nn.w[j];matrix_record[j*16+:16]=before_w[j];
    if(before_w[j]!==shared_w[j])$fatal(1,"held-out weights changed before choice");
   end
   issue(TEST,A,1,idx>=2);awaiting_action=0;
   while(!done && !fault)begin
    if(action_valid)begin
     if(awaiting_action)$fatal(1,"two commitments");awaiting_action=1;chosen=action;
    end
    @(negedge clk);
   end
   if(fault || !sealed || missing || weight_write || dut.nn.pending)$fatal(1,"held-out protocol");
   if(awaiting_action===resting || phase!==shared_rng)$fatal(1,"choice or random-state drift");
   if((^{tr0,tr1,s0,s1,action,resting,exploring,missing})===1'bx)$fatal(1,"unknown signal");
   if(awaiting_action && chosen!==action)$fatal(1,"reported choice differs from committed action");
   if(tr0!=={prototype_mask(idx%2==0 ? C : E),prototype_mask(B),prototype_mask(16'h6666)} ||
      tr1!=={prototype_mask(idx%2==0 ? E : C),prototype_mask(D),prototype_mask(16'h9999)})
      $fatal(1,"propagation does not match separately observed events");
   path0={idx>=2 ? 32'd0 : tr0[95:64],tr0[63:32]};
   path1={idx>=2 ? 32'd0 : tr1[95:64],tr1[63:32]};
   if(s0!==projected(path0,0) || s1!==projected(path1,1))$fatal(1,"test projection mismatch");
   $display("matrix %0d %01024h",idx,matrix_record);
   for(j=0;j<256;j=j+1)if(dut.nn.w[j]!==shared_w[j])$fatal(1,"readout changed");
   for(j=0;j<1024;j=j+1)if(dut.bg.mem[j]!==frozen_g[j])$fatal(1,"edge changed during test");
   traces0[idx]=tr0;traces1[idx]=tr1;pleft[idx]=s0;pright[idx]=s1;
   elapsed[idx]=clock_no-issued;choices[idx]=action;validity[idx]=awaiting_action;random_pick[idx]=exploring;
   // Log measurements separately from the summary. The checker recomputes
   // latency, choice and the pair outcome rather than trusting a PASS label.
   $display("record %0d %0d %0d %0d %b %b %b %0d %0d %024h %024h",idx,elapsed[idx],s0,s1,action,awaiting_action,exploring,phase,updates,tr0,tr1);
  end
 endtask
 task automatic paired(input integer idx);
  integer j;
  begin
   start_trial();
   // Seed is fixed to exercise both branches in the first six zero-weight choices.
   // Engineering coverage only. Never filter failed seeds out of a research run.
   for(j=0;j<6;j=j+1)experience(EXPLORE,A,0);
   if(visit0!=3 || visit1!=3)$fatal(1,"fork coverage %d %d",visit0,visit1);
   for(j=0;j<256;j=j+1)if(dut.nn.w[j]!==0)$fatal(1,"readout was trained at A");
   for(j=0;j<3;j=j+1)begin show_edge(X,C);show_edge(Y,E);end
   for(j=0;j<12;j=j+1)experience(DIRECT,j%2==0 ? X : Y,j%4<2);
   if(updates==0)$fatal(1,"no actual feedback update");
   if(idx==0)begin
    for(j=0;j<256;j=j+1)shared_w[j]=dut.nn.w[j];shared_rng=phase;
   end
   // Only these two downstream relations differ. No change to the calibration head.
   for(j=0;j<3;j=j+1)begin
    show_edge(B,idx%2==0 ? C : E);show_edge(D,idx%2==0 ? E : C);
   end
   if(dut.bg.live!==8 || dut.bg.observations!==36 || phase!==shared_rng)$fatal(1,"exposure drift");
   for(j=0;j<1024;j=j+1)frozen_g[j]=dut.bg.mem[j];
   test_once(idx);
   // We must not be able to resume training after the held-out query.
   issue(OBS,X,0,0);repeat(3)@(negedge clk);
   if(!fault || fb_ready || dut.bg.observations!==36)$fatal(1,"training reopened");
  end
 endtask
 integer controller_bits;
 initial begin
  controller_bits=$bits({dut.state,dut.ticks,dut.kind,dut.origin,dut.dest,dut.locked_phase,dut.fuel,
    dut.need_bit,dut.ablate,dut.branch,dut.actual,dut.done,dut.fault,dut.sealed,dut.action_valid,
    dut.action,dut.resting,dut.exploring,dut.missing,dut.weight_write,dut.trace_a,dut.trace_b,dut.pred_a,dut.pred_b});
  if(controller_bits!=361 || (1664+448+1152+64+64+704)!=4096)$fatal(1,"review private storage");
  for(turn=0;turn<4;turn=turn+1)paired(turn);
  if(traces0[0][63:0]!==traces0[1][63:0] || traces1[0][63:0]!==traces1[1][63:0])$fatal(1,"first link changed");
  if(traces0[0][95:64]===traces1[0][95:64] || traces0[0][95:64]!==traces1[1][95:64] ||
     traces1[0][95:64]!==traces0[1][95:64])$fatal(1,"distal swap not propagated");
  for(turn=0;turn<2;turn=turn+1)begin
   if(traces0[turn]!==traces0[turn+2] || traces1[turn]!==traces1[turn+2] || elapsed[turn]!=elapsed[turn+2])$fatal(1,"ablation mismatched");
  end
  if(pleft[2]!==pleft[3] || pright[2]!==pright[3] || choices[2]!==choices[3] || validity[2]!==validity[3])$fatal(1,"possible leak");
  $display("paired first choices both correct without exploration: %d",validity[0] && validity[1] && !random_pick[0] && !random_pick[1] && !choices[0] && choices[1]);
  start_trial();issue(TEST,A,1,0);finish_ok();if(!missing || action_valid)$fatal(1,"absent link accepted");
  start_trial();issue(EXPLORE,A,0,0);fb_valid=1;@(negedge clk);fb_valid=0;
  if(!fault || dut.bg.observations!==0)$fatal(1,"early feedback accepted");
  $display("PASS: engineering checks only, not cognitive success");$finish;
 end
 initial begin #120000000;$fatal(1,"bounded test timeout");end
endmodule
`default_nettype wire
