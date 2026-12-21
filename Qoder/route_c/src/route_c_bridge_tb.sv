`timescale 1ns/1ps
`default_nettype none
// Wiring test only. Compile with route_c_bridge.sv, growth.v, counter.v,
// F01 learn.v and prob.v, and a single matching hh_latency.v. No UART or board I/O.
module route_c_bridge_tb;
 reg clk=0,rst=1,own=0,req=0,mask=0,second=1;
 reg [15:0] cue=16'h000f;
 always #10 clk=!clk;
 wire idle,finish,fault,valid,gs,ga,gd,ns,nd;
 wire [7:0] go,no; wire [87:0] gp; wire [127:0] gr;
 wire [255:0] np;wire [47:0] nr;wire [31:0] left_s,right_s;
 wire [95:0] obs;wire [63:0] sample;wire signed [31:0] score0,score1;
 wire [4:0] motor;wire [15:0] phase,watch_w;
 reg train=0,init=0,write_weight=0;reg [87:0] frame=0;
 integer i,j;integer senses=0,cancels=0;
 route_c_bridge dut(.clk(clk),.rst(rst),.request(req),.cue(cue),.demand(1'b1),.reserve(5'd24),
  .second_pair(second),.mask_late(mask),.idle(idle),.done(finish),.fault(fault),.valid(valid),
  .bg_start(gs),.bg_op(go),.bg_packet(gp),.bg_available(ga),.bg_done(gd),.bg_result(gr),
  .nn_start(ns),.nn_op(no),.nn_packet(np),.nn_done(nd),.nn_result(nr),.nn_left(left_s),.nn_right(right_s),
  .observed(obs),.presented(sample),.left_score(score0),.right_score(score1),.motor_record(motor));
 growth bg(.clk(clk),.rst(rst),.start(own?gs:train),.op(own?go:8'd16),.packet(own?gp:frame),.done(gd),.result(gr),.available(ga));
 neuron nn(.clk(clk),.rst(rst),.start(own?ns:init),.flags(own?no:8'hd0),.world(own?np:256'h1234),
  .index(7'd0),.write_w(write_weight),.restore(1'b0),.wa(8'd34),.wd(16'd1),.seed_in(16'd1),
  .phase(phase),.watch_w(watch_w),.left_s(left_s),.right_s(right_s),.done(nd),.result(nr));
 always @(posedge clk) if(own && !rst)begin
  if(gs && (!ga || (go!=17 && go!=22)))$fatal(1,"bad growth access");
  if(ns)begin
   if(no==8'hd1)senses<=senses+1;
   else if(no==8'hd3)cancels<=cancels+1;
   else $fatal(1,"unexpected F01 write");
  end
 end
 task automatic present(input [15:0] stimulus,input first);
 begin
  while(!ga)@(negedge clk);
  frame={39'b0,first,32'b0,stimulus};train=1;@(negedge clk);train=0;
  while(!gd)@(negedge clk);
 end endtask
 task automatic measure(input [15:0] stimulus,input erase,input late);
 begin
  if(!idle)$fatal(1,"not idle");
  own=1;mask=erase;cue=stimulus;second=late;req=1;@(negedge clk);req=0;
  // Perturb the live input pins after capture: must not change this transaction.
  cue=16'hffff;mask=!erase;second=!late;
  while(!finish)@(negedge clk);
  if(fault || !idle || nn.pending || phase!==16'h1234 || nn.age!==0)$fatal(1,"probe modified F01 state");
  if(bg.observations!==16'd12 || bg.live!==6'd3)$fatal(1,"probe recruited/trained");
  for(j=0;j<256;j=j+1)if(nn.w[j]!==((j==34)?16'd1:16'd0))$fatal(1,"unexpected weight change");
 end endtask
 initial begin
  repeat(4)@(negedge clk);rst=0;init=1;@(negedge clk);init=0;
  while(!nd)@(negedge clk);
  // Known diagonal coefficient tests the physical lane mapping, NOT learned intelligence.
  write_weight=1;@(negedge clk);write_weight=0;
  for(i=0;i<3;i=i+1)begin
   present(16'h000f,1);present(16'h00f0,0);
   present(16'h00f0,1);present(16'h0f00,0);
  end
  measure(16'h000f,0,1);
  if(valid!==1 || obs!=={32'd4,32'd2,32'd1} || sample!=={32'd4,32'd2})$fatal(1,"two-link readback");
  if(score0!==-32'sd11 || score1!==-32'sd11)$fatal(1,"intact trace score");
  measure(16'h000f,1,1);
  if(valid!==1 || obs!=={32'd4,32'd2,32'd1} || sample!=={32'd0,32'd2})$fatal(1,"mask mismatch");
  if(score0!==32'sd17 || score1!==32'sd17)$fatal(1,"masked trace score");
  measure(16'h00f0,0,0);
  if(valid!==1 || sample!=={32'd4,32'd2})$fatal(1,"direct link readback");
  measure(16'hf000,0,1);
  if(valid!==0 || obs!==96'b0)$fatal(1,"unknown stimulus accepted");
  if(senses!=4 || cancels!=4)$fatal(1,"unbalanced probes");
  $display("PASS: transport, state isolation and diagnostic mask only");$finish;
 end
 // Static declaration audit, not a synthesis result. Any new state needs inventory review.
 // Sum element widths explicitly; avoid assuming $bits of unpacked arrays is portable.
 integer g_bits,c_bits,n_bits,b_bits,audit_bits;
 initial begin : storage_contract
  g_bits=$size(bg.mem)*$bits(bg.mem[0])+$size(bg.proto)*$bits(bg.proto[0])
    +$size(bg.uses)*$bits(bg.uses[0])+$size(bg.waves)*$bits(bg.waves[0])
    +$size(bg.latency)*$bits(bg.latency[0])
    +$bits({bg.inhibited,bg.history,bg.state,bg.addr,bg.live,bg.entries,bg.observations,
      bg.pruned,bg.cycles,bg.conflicts,bg.previous,bg.winner,bg.best,bg.was,bg.novel,
      bg.clash,bg.split,bg.overflow,bg.tied,bg.index,bg.distance,bg.ev,bg.operation,
      bg.age_clock,bg.waiting,bg.rounds,bg.manual,bg.active,bg.recent,bg.older,bg.next_active,
      bg.wave,bg.autonomous,bg.total,bg.cut,bg.ignore_negative,bg.winner_bit,bg.seen_contradiction,
      bg.witness,bg.free_steps,bg.free_fires,bg.since_wave,bg.last_free,bg.propagated,bg.done,bg.result});
  c_bits=$size(bg.detector.bank)*$bits(bg.detector.bank[0])
    +$bits({bg.detector.count,bg.detector.i,bg.detector.j,bg.detector.a,bg.detector.b,bg.detector.q,
      bg.detector.step,bg.detector.term,bg.detector.comparable,bg.detector.refuted,bg.detector.crossgroup,
      bg.detector.witness,bg.detector.shift_pair,bg.detector.done,bg.detector.result});
  n_bits=$size(nn.w)*$bits(nn.w[0])+$size(nn.saved)*$bits(nn.saved[0])
    +$bits({nn.st,nn.op,nn.addr,nn.rng,nn.age,nn.srng,nn.sage,nn.live,nn.pending,nn.valid,
      nn.demand,nn.side,nn.linear,nn.motor,nn.y,nn.frozen,nn.samples,nn.head,nn.p0,nn.p1,
      nn.f,nn.b,nn.weight,nn.mul0,nn.mul1,nn.d0,nn.d1,nn.reserve,nn.resting,nn.done,nn.result});
  b_bits=$bits({dut.state,dut.held_cue,dut.ticks,dut.held_demand,dut.late_pair,dut.ablate,
      dut.fuel,dut.no_frontier,dut.done,dut.fault,dut.valid,dut.observed,dut.presented,
      dut.left_score,dut.right_score,dut.motor_record});
  audit_bits=$size(bg.synapse_obs)*$bits({bg.synapse_obs[0],bg.synapse_reason[0],bg.synapse_meta[0]})
    +$size(bg.born_obs)*$bits({bg.born_obs[0],bg.birth_distance[0],bg.birth_parent[0],bg.birth_meta[0],
      bg.birth_stimulus[0],bg.birth_reason[0],bg.birth_conflict[0],bg.propagation_count[0],
      bg.last_wave[0],bg.last_parent_mask[0],bg.last_prop_stimulus[0]});
  $display("inventory bits: growth=%0d counter=%0d neuron=%0d bridge=%0d observation=%0d",g_bits,c_bits,n_bits,b_bits,audit_bits);
  if(g_bits!=12863 || c_bits!=3337 || n_bits!=8612 || b_bits!=277 || audit_bits!=63744)
    $fatal(1,"inventory changed; review field widths and agent visibility");
  if(g_bits>1664*8 || c_bits>448*8 || n_bits>1152*8 || b_bits>64*8 ||
     (1664+448+1152+64+64+704)!=4096)$fatal(1,"private allocation exceeded");
 end
 initial begin #20000000;$fatal(1,"timeout");end
endmodule
`default_nettype wire
